import json

import pytest
from fastapi.testclient import TestClient

from app.api import app
from app.graph import build_graph
from app.store import connection
from app.worker import tick


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_DB", str(tmp_path / "test.db"))
    monkeypatch.setenv("AGENT_TOKEN", "test-token-at-least-24-characters")
    monkeypatch.setenv("AGENT_MODE", "demo")
    with TestClient(app) as client:
        graph, db = build_graph(str(tmp_path / "checkpoints.db"))
        yield client, graph, tmp_path
        db.close()


HEADERS = {"Authorization": "Bearer test-token-at-least-24-characters", "Idempotency-Key": "test-key-001"}
BODY = {
    "topic": "Research reliability",
    "evidence": [{"id": "E1", "title": "Spec", "text": "Approval is required."}],
}


def create(client):
    r = client.post("/api/runs", headers=HEADERS, json=BODY)
    assert r.status_code == 202
    return r.json()["id"]


@pytest.mark.parametrize("approved,status", [(True, "completed"), (False, "rejected")])
def test_persistent_approval(setup, approved, status):
    client, graph, path = setup
    run_id = create(client)
    assert tick(graph)
    result = client.get(f"/api/runs/{run_id}", headers=HEADERS).json()
    assert result["status"] == "awaiting_approval"
    assert result["result"]["claims"][0]["evidence_ids"] == ["E1"]
    # New graph connection models a worker process restart while paused.
    restarted, db = build_graph(str(path / "checkpoints.db"))
    try:
        assert (
            client.post(
                f"/api/runs/{run_id}/decision", headers=HEADERS, json={"approved": approved}
            ).status_code
            == 200
        )
        assert tick(restarted)
        assert client.get(f"/api/runs/{run_id}", headers=HEADERS).json()["status"] == status
        assert (
            client.post(
                f"/api/runs/{run_id}/decision", headers=HEADERS, json={"approved": approved}
            ).status_code
            == 409
        )
    finally:
        db.close()


def test_auth_idempotency_and_tenant(setup, monkeypatch):
    client, graph, _ = setup
    assert client.post("/api/runs", json=BODY, headers={"Idempotency-Key": "test-key-001"}).status_code == 401
    run_id = create(client)
    assert create(client) == run_id
    assert (
        client.post("/api/runs", json={**BODY, "topic": "Changed topic"}, headers=HEADERS).status_code == 409
    )
    monkeypatch.setenv("AGENT_TENANT", "other")
    assert client.get(f"/api/runs/{run_id}", headers=HEADERS).status_code == 404
    assert client.get("/api/runs", headers=HEADERS).json() == []


def test_cancel_and_validation(setup):
    client, graph, _ = setup
    assert (
        client.post("/api/runs", headers=HEADERS, json={**BODY, "evidence": BODY["evidence"] * 2}).status_code
        == 422
    )
    run_id = create(client)
    assert client.post(f"/api/runs/{run_id}/cancel", headers=HEADERS).status_code == 200
    assert not tick(graph)


def test_failure_and_retry(setup):
    client, graph, _ = setup
    run_id = create(client)
    with connection() as db:
        db.execute("UPDATE runs SET input=? WHERE id=?", (json.dumps({**BODY, "evidence": []}), run_id))
    tick(graph)
    assert client.get(f"/api/runs/{run_id}", headers=HEADERS).json()["status"] == "failed"
    assert client.post(f"/api/runs/{run_id}/retry", headers=HEADERS).status_code == 200
