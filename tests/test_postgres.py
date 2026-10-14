import os
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from app.api import app
from app.graph import build_graph
from app.security import Principal
from app.store import connection
from app.worker import tick

pytestmark = pytest.mark.skipif(
    not os.getenv("PG_TEST_API_URL"), reason="Requires isolated PostgreSQL test database"
)


@pytest.fixture
def pg(monkeypatch):
    monkeypatch.setenv("AGENT_DATABASE_URL", os.environ["PG_TEST_WORKER_URL"])
    with connection() as db:
        assert db.execute("SELECT current_database()").fetchone()[0].endswith("_test")
        for table in ("events", "model_calls", "runs", "request_nonces", "worker_state"):
            db.execute(f"DELETE FROM {table}")
    monkeypatch.setenv("AGENT_DATABASE_URL", os.environ["PG_TEST_API_URL"])
    monkeypatch.setenv("AGENT_CHECKPOINT_URL", os.environ["PG_TEST_WORKER_URL"])
    monkeypatch.setenv("AGENT_AUTH_MODE", "token")
    monkeypatch.setenv("AGENT_TOKEN", "postgres-test-token-with-long-secret")
    monkeypatch.setenv("AGENT_TENANT", str(uuid.uuid4()))
    monkeypatch.setenv("AGENT_MODE", "demo")
    headers = {"Authorization": "Bearer postgres-test-token-with-long-secret"}
    with TestClient(app) as client:
        yield client, headers, monkeypatch


def create(client, headers):
    response = client.post(
        "/api/runs",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={
            "topic": "Postgres validation",
            "evidence": [{"id": "E1", "title": "Source", "text": "An independent reviewer approves."}],
        },
    )
    assert response.status_code == 202, response.text
    return response.json()["id"]


def test_postgres_rls_and_checkpoint_restart(pg):
    client, headers, monkeypatch = pg
    run_id = create(client, headers)
    tenant = os.environ["AGENT_TENANT"]
    with connection() as db:
        assert db.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone() is None
    with connection(Principal("another-org", "local-operator")) as db:
        assert db.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone() is None
    monkeypatch.setenv("AGENT_DATABASE_URL", os.environ["PG_TEST_WORKER_URL"])
    graph, handle = build_graph("unused")
    try:
        assert tick(graph)
    finally:
        handle.close()
    monkeypatch.setenv("AGENT_DATABASE_URL", os.environ["PG_TEST_API_URL"])
    assert client.get(f"/api/runs/{run_id}", headers=headers).json()["status"] == "awaiting_approval"
    assert (
        client.post(f"/api/runs/{run_id}/decision", headers=headers, json={"approved": True}).status_code
        == 200
    )
    monkeypatch.setenv("AGENT_DATABASE_URL", os.environ["PG_TEST_WORKER_URL"])
    restarted, handle = build_graph("unused")
    try:
        assert tick(restarted)
        with connection() as db:
            assert (
                db.execute("SELECT status FROM runs WHERE id=? AND tenant=?", (run_id, tenant)).fetchone()[0]
                == "completed"
            )
    finally:
        handle.close()


def test_two_workers_and_expired_lease(pg):
    client, headers, monkeypatch = pg
    ids = [create(client, headers) for _ in range(4)]
    monkeypatch.setenv("AGENT_DATABASE_URL", os.environ["PG_TEST_WORKER_URL"])
    with connection() as db:
        db.execute(
            "UPDATE runs SET status='running',lease_owner='dead-worker',lease_until=? WHERE id=?",
            (time.time() - 5, ids[0]),
        )

    def work(_):
        graph, handle = build_graph("unused")
        try:
            return sum(tick(graph) for _ in range(4))
        finally:
            handle.close()

    with ThreadPoolExecutor(2) as pool:
        counts = list(pool.map(work, [1, 2]))
    assert sum(counts) == 4
    with connection() as db:
        for run_id in ids:
            assert (
                db.execute("SELECT status FROM runs WHERE id=?", (run_id,)).fetchone()[0]
                == "awaiting_approval"
            )
            assert (
                db.execute(
                    "SELECT count(*) FROM events WHERE run_id=? AND stage='writer'", (run_id,)
                ).fetchone()[0]
                == 1
            )


def test_monitor_role_is_column_limited(pg):
    import psycopg

    client, headers, monkeypatch = pg
    create(client, headers)
    with psycopg.connect(os.environ["AGENT_DATABASE_ADMIN_URL"], autocommit=True) as db:
        db.execute("SET ROLE agent_monitor")
        assert db.execute("SELECT count(*) FROM agent_data.runs").fetchone()[0] == 1
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            db.execute("SELECT input FROM agent_data.runs")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            db.execute("UPDATE agent_data.runs SET status='cancelled'")
