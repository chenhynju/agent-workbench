import ipaddress
import json
import os
import re
import time
from datetime import UTC, datetime
from urllib.parse import parse_qs, urlsplit

import httpx

from app.store import connection
from app.telemetry import emit


class SearchUnavailable(Exception):
    code = "search_unavailable"


def safe_source_url(value):
    if not isinstance(value, str) or len(value) > 1000:
        return False
    try:
        parsed = urlsplit(value)
        host = parsed.hostname or ""
        if (
            parsed.scheme not in {"http", "https"}
            or parsed.username
            or parsed.password
            or parsed.port not in {None, 80, 443}
        ):
            return False
        if not host or host in {"localhost", "metadata.google.internal"} or "%" in host or host.isdigit():
            return False
        try:
            if not ipaddress.ip_address(host).is_global:
                return False
        except ValueError:
            if "." not in host or not re.fullmatch(r"[A-Za-z0-9.-]+", host):
                return False
        return not {k.lower() for k in parse_qs(parsed.query)} & {
            "token",
            "api_key",
            "apikey",
            "password",
            "access_token",
            "signature",
        }
    except ValueError:
        return False


def web_evidence(run_id, tenant, topic, existing):
    if not os.getenv("TAVILY_API_KEY"):
        raise SearchUnavailable("Search credentials missing")
    month = datetime.now(UTC).strftime("%Y-%m")
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        from app.usage import call_context

        owner = call_context.get().get("lease_owner")
        if owner:
            owned = db.execute(
                "SELECT lease_owner FROM runs WHERE id=? AND status='running'", (run_id,)
            ).fetchone()
            if not owned or owned["lease_owner"] != owner:
                raise SearchUnavailable("Worker no longer owns this search")
        previous = db.execute("SELECT * FROM search_calls WHERE run_id=?", (run_id,)).fetchone()
        if previous:
            if previous["status"] == "completed":
                return json.loads(previous["evidence"])
            raise SearchUnavailable("Prior search outcome requires operator reconciliation")
        count = db.execute(
            "SELECT count(*) FROM search_calls WHERE tenant=? AND month=?", (tenant, month)
        ).fetchone()[0]
        global_count = db.execute("SELECT count(*) FROM search_calls WHERE month=?", (month,)).fetchone()[0]
        if global_count >= int(os.getenv("SEARCH_GLOBAL_MONTHLY_CALL_LIMIT", "1000")):
            raise SearchUnavailable("Platform search quota exceeded")
        if count >= int(os.getenv("SEARCH_MONTHLY_CALL_LIMIT", "1000")):
            raise SearchUnavailable("Search quota exceeded")
        db.execute(
            "INSERT INTO search_calls(run_id,tenant,month,status,created) VALUES(?,?,?,?,?)",
            (run_id, tenant, month, "started", time.time()),
        )
    started = time.monotonic()
    failure = "uncertain"
    code = "search_transport"
    try:
        with httpx.Client(timeout=30, follow_redirects=False, trust_env=False) as client:
            response = client.post(
                "https://api.tavily.com/search",
                headers={"Authorization": "Bearer " + os.environ["TAVILY_API_KEY"]},
                json={
                    "query": topic,
                    "search_depth": "basic",
                    "max_results": 5,
                    "include_raw_content": False,
                    "include_answer": False,
                    "include_usage": True,
                    "include_published_date": True,
                },
            )
        if response.status_code in {400, 401, 403, 422, 429, 432, 433}:
            failure, code = (
                "failed",
                "search_authentication" if response.status_code in {401, 403} else "search_rejected",
            )
            raise SearchUnavailable("Search request rejected")
        response.raise_for_status()
        code = "search_invalid_response"
        if len(response.content) > 2_000_000:
            raise SearchUnavailable("Search response too large")
        data = response.json()
        results = data.get("results")
        if not isinstance(results, list):
            raise SearchUnavailable("Search results missing")
        start = max((int(e["id"][1:]) for e in existing), default=0)
        evidence = []
        fetched = datetime.now(UTC).isoformat()
        for item in results[:5]:
            if not isinstance(item, dict) or not safe_source_url(item.get("url")):
                continue
            text = str(item.get("content") or "")[:4000].strip()
            if text:
                evidence.append(
                    {
                        "id": f"E{start + len(evidence) + 1}",
                        "title": str(item.get("title") or urlsplit(item["url"]).hostname)[:200],
                        "text": text,
                        "url": item["url"],
                        "retrieved_at": fetched,
                        "published_date": str(item.get("published_date") or "")[:100],
                        "source": "web",
                    }
                )
        credits = data.get("usage", {}).get("credits")
        if type(credits) is not int or not 0 <= credits <= 100:
            credits = None
        if not evidence:
            raise SearchUnavailable("Search returned no usable public evidence")
        duration = int((time.monotonic() - started) * 1000)
        with connection() as db:
            db.execute(
                "UPDATE search_calls SET status='completed',evidence=?,credits=?,completed=?,duration_ms=? WHERE run_id=?",
                (json.dumps(evidence, ensure_ascii=False), credits, time.time(), duration, run_id),
            )
        emit(
            "search_completed",
            actor=call_context.get().get("actor"),
            run_id=run_id,
            tenant=tenant,
            duration_ms=duration,
            credits=credits,
            result_count=len(evidence),
        )
        return evidence
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError, SearchUnavailable):
        duration = int((time.monotonic() - started) * 1000)
        with connection() as db:
            db.execute(
                "UPDATE search_calls SET status=?,error_code=?,completed=?,duration_ms=? WHERE run_id=?",
                (failure, code, time.time(), duration, run_id),
            )
        emit(
            "search_failed",
            actor=call_context.get().get("actor"),
            run_id=run_id,
            tenant=tenant,
            status=failure,
            error_code=code,
            duration_ms=duration,
        )
        # Paid/unknown requests are never automatically re-dispatched.
        raise SearchUnavailable(
            "Search provider failed; check operational logs and reconcile before retry"
        ) from None
