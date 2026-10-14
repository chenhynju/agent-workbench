import httpx
import pytest

from app.search import SearchUnavailable, web_evidence
from app.store import connection, init


def test_search_cached_and_ids_are_stable(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_DB", str(tmp_path / "search.db"))
    monkeypatch.setenv("TAVILY_API_KEY", "search-secret")
    init()
    calls = []

    class Client:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def post(self, url, **kwargs):
            calls.append(kwargs["json"])
            return httpx.Response(
                200,
                request=httpx.Request("POST", url),
                json={
                    "results": [
                        {"title": "Source", "url": "https://example.com/article", "content": "A cited fact."}
                    ],
                    "usage": {"credits": 1},
                },
            )

    monkeypatch.setattr("app.search.httpx.Client", Client)
    evidence = [{"id": "E2", "title": "Source", "text": "Private evidence is never a search query."}]
    first = web_evidence("run", "org", "Question", evidence)
    assert first == web_evidence("run", "org", "Question", evidence)
    assert first[0]["id"] == "E3"
    assert len(calls) == 1 and calls[0]["query"] == "Question"


def test_search_uncertain_outcome_not_redispatched(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_DB", str(tmp_path / "search.db"))
    monkeypatch.setenv("TAVILY_API_KEY", "test")
    init()
    with connection() as db:
        db.execute(
            "INSERT INTO search_calls(run_id,tenant,month,status,created) VALUES(?,?,?,?,?)",
            ("run", "org", "2026-10", "started", 1),
        )
    with pytest.raises(SearchUnavailable):
        web_evidence("run", "org", "Question", [])


def test_global_search_quota_spans_tenants(tmp_path, monkeypatch):
    from datetime import UTC, datetime

    monkeypatch.delenv("AGENT_DATABASE_URL", raising=False)
    monkeypatch.setenv("AGENT_DB", str(tmp_path / "global-search.db"))
    monkeypatch.setenv("TAVILY_API_KEY", "test")
    monkeypatch.setenv("SEARCH_GLOBAL_MONTHLY_CALL_LIMIT", "1")
    monkeypatch.setenv("SEARCH_MONTHLY_CALL_LIMIT", "100")
    init()
    with connection() as db:
        db.execute(
            "INSERT INTO search_calls(run_id,tenant,month,status,created) VALUES(?,?,?,?,?)",
            ("prior-run", "another-org", datetime.now(UTC).strftime("%Y-%m"), "started", 1),
        )

    def forbidden_network(*args, **kwargs):
        raise AssertionError("Global quota must reject before calling the search provider")

    monkeypatch.setattr("app.search.httpx.Client", forbidden_network)
    with pytest.raises(SearchUnavailable, match="Platform search quota"):
        web_evidence("new-run", "new-org", "Question", [])
    with connection() as db:
        assert db.execute("SELECT count(*) FROM search_calls").fetchone()[0] == 1


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/a",
        "http://169.254.169.254/a",
        "https://user:pwd@example.com",
        "https://example.com/?token=private",
        "javascript:alert(1)",
    ],
)
def test_nonpublic_search_sources_rejected(url):
    from app.search import safe_source_url

    assert not safe_source_url(url)


def test_failed_search_status_and_no_replay(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_DB", str(tmp_path / "search-fail.db"))
    monkeypatch.setenv("TAVILY_API_KEY", "search-secret")
    init()
    calls = []

    class Client:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def post(self, url, **kwargs):
            calls.append(1)
            return httpx.Response(401, request=httpx.Request("POST", url), json={"error": "search-secret"})

    monkeypatch.setattr("app.search.httpx.Client", Client)
    for _ in range(2):
        with pytest.raises(SearchUnavailable):
            web_evidence("run", "org", "Question", [])
    with connection() as db:
        row = db.execute("SELECT * FROM search_calls").fetchone()
    assert row["status"] == "failed" and row["error_code"] == "search_authentication"
    assert len(calls) == 1
    assert "search-secret" not in str(dict(row))
