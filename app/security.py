import base64
import binascii
import hashlib
import hmac
import json
import os
import time
from dataclasses import dataclass

from fastapi import HTTPException, Request

from app.store import connection


@dataclass(frozen=True)
class Principal:
    tenant: str
    actor: str
    visibility: str = "all"
    bridge: bool = False


def report_digest(report):
    return hashlib.sha256(
        json.dumps(report, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    ).hexdigest()


def required_scope(method, path):
    if path == "/api/workbench/experiments" or path.startswith("/api/workbench/experiments/"):
        if method == "GET":
            return "experiments:read"
        if path.endswith("/cancel"):
            return "experiments:manage"
        if path.endswith("/archive") and method != "GET":
            return "experiments:manage"
        if path.endswith("/finalize") or path.endswith("/predict") or path.endswith("/replay") or path.endswith("/jobs"):
            return "experiments:train"
        return "experiments:plan"
    if path == "/api/workbench/datasets" or path.startswith("/api/workbench/datasets/"):
        return "datasets:read" if method == "GET" else "datasets:manage"
    if path.startswith("/api/workbench/"):
        if method == "GET":
            return "agent:read"
        if path.endswith("/cancel"):
            return "agent:manage"
        return "agent:create"
    if path == "/api/operations":
        return "agent:observe"
    if method == "GET":
        return "agent:read"
    if path == "/api/runs":
        return "agent:create"
    if path.endswith("/decision"):
        return "agent:approve"
    return "agent:manage"


async def auth(request: Request):
    if os.getenv("AGENT_AUTH_MODE", "token") != "bridge":
        token = os.getenv("AGENT_TOKEN", "")
        if not token or not hmac.compare_digest(request.headers.get("authorization", ""), "Bearer " + token):
            raise HTTPException(401, "Unauthorized")
        return Principal(os.getenv("AGENT_TENANT", "local"), "local-operator")
    context = request.headers.get("x-agent-context", "")
    signature = request.headers.get("x-agent-signature", "")
    secret = os.getenv("AGENT_BRIDGE_SECRET", "")
    if len(context) > 4096 or not context or len(secret) < 32:
        raise HTTPException(401, "Invalid internal authentication")
    body = await request.body()
    signed_path = request.url.path
    if signed_path == "/api/workbench/datasets" and request.url.query:
        signed_path += "?" + request.url.query
    material = "\n".join([request.method, signed_path, hashlib.sha256(body).hexdigest(), context])
    expected = hmac.new(secret.encode(), material.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(signature, expected):
        raise HTTPException(401, "Invalid internal signature")
    try:
        claims = json.loads(base64.urlsafe_b64decode(context + "=" * (-len(context) % 4)))
        now = int(time.time())
        if not now < claims["expires"] <= now + 65 or not claims["tenant"] or not claims["actor"]:
            raise ValueError()
        if claims["visibility"] not in {"all", "self"} or len(claims["nonce"]) > 100:
            raise ValueError()
        if request.method == "POST" and request.url.path in {"/api/runs", "/api/workbench/tasks", "/api/workbench/data-plans"}:
            if claims.get("request_key") != request.headers.get("idempotency-key"):
                raise HTTPException(401, "Internal request key mismatch")
        scope = required_scope(request.method, request.url.path)
        if scope not in claims["scopes"]:
            raise HTTPException(403, "Missing operation permission")
    except (ValueError, KeyError, TypeError, binascii.Error):
        raise HTTPException(401, "Invalid internal context") from None
    # A signed request is bound to method/path/body, expires quickly, and is accepted once.
    with connection() as db:
        db.execute("DELETE FROM request_nonces WHERE expires < ?", (now,))
        cursor = db.execute(
            "INSERT OR IGNORE INTO request_nonces(nonce,expires) VALUES(?,?)",
            (claims["nonce"], claims["expires"]),
        )
        if not cursor.rowcount:
            raise HTTPException(401, "Replayed internal request")
    request.state.tenant = claims["tenant"]
    request.state.actor = claims["actor"]
    try:
        import uuid

        request.state.trace_id = str(uuid.UUID(claims.get("trace_id", "")))
    except (ValueError, TypeError, AttributeError):
        pass
    return Principal(claims["tenant"], claims["actor"], claims["visibility"], True)
