"""Real-role PostgreSQL acceptance; an isolated *_test database is mandatory."""
import base64
import json
import os
import uuid

import pytest
from fastapi.testclient import TestClient

from app.api import app
from app.graph import build_graph
from app.security import Principal
from app.store import connection
from app.worker import tick

pytestmark = pytest.mark.skipif(not os.getenv("PG_TEST_API_URL"), reason="Isolated PostgreSQL required")


@pytest.fixture
def pg_data(monkeypatch, tmp_path):
    monkeypatch.setenv("AGENT_DATABASE_URL", os.environ["PG_TEST_API_URL"])
    monkeypatch.setenv("AGENT_CHECKPOINT_URL", os.environ["PG_TEST_WORKER_URL"])
    monkeypatch.setenv("WORKBENCH_DIR", str(tmp_path / "files"))
    monkeypatch.setenv("AGENT_AUTH_MODE", "token")
    monkeypatch.setenv("AGENT_TOKEN", "pg-data-acceptance-token-with-sufficient-length")
    monkeypatch.setenv("AGENT_MODE", "demo")
    tenant = str(uuid.uuid4())
    monkeypatch.setenv("AGENT_TENANT", tenant)
    with connection(Principal(tenant, "local-operator")) as db:
        assert db.execute("SELECT current_database()").fetchone()[0].endswith("_test")
    with TestClient(app) as client:
        yield client, {"Authorization": "Bearer pg-data-acceptance-token-with-sufficient-length"}, tenant


def test_real_rls_confirmation_restart_and_atomic_version(pg_data, monkeypatch):
    client, headers, tenant = pg_data
    asset = client.post("/api/workbench/assets", headers=headers, json={
        "name": "data.csv", "content": base64.b64encode(b"id,region,amount\n001,A,10.05\n002,A,20.10\n003,B,8.75\n").decode(),
    })
    assert asset.status_code == 201, asset.text
    response = client.post("/api/workbench/data-plans", headers={**headers, "Idempotency-Key": str(uuid.uuid4())}, json={
        "goal": "销售核对", "kind": "analysis", "assets": [asset.json()["id"]], "outputs": ["xlsx"],
    })
    assert response.status_code == 202, response.text
    identifier = response.json()["id"]
    monkeypatch.setenv("AGENT_DATABASE_URL", os.environ["PG_TEST_WORKER_URL"])
    graph, handle = build_graph("unused")
    try:
        for _ in range(10):
            assert tick(graph)
            with connection() as db:
                if db.execute("SELECT status FROM runs WHERE id=?", (identifier,)).fetchone()[0] != "queued":
                    break
    finally:
        handle.close()
    monkeypatch.setenv("AGENT_DATABASE_URL", os.environ["PG_TEST_API_URL"])
    draft = client.get(f"/api/workbench/data-plans/{identifier}", headers=headers).json()
    assert draft["status"] == "waiting_confirmation"
    with connection(Principal(str(uuid.uuid4()), "local-operator")) as db:
        assert db.execute("SELECT * FROM wb_data_plans WHERE run_id=?", (identifier,)).fetchone() is None
    with connection(Principal(tenant, "another-member", "self")) as db:
        assert db.execute("SELECT * FROM wb_data_plans WHERE run_id=?", (identifier,)).fetchone() is None
    with connection(Principal(tenant, "local-operator", "self")) as db:
        assert db.execute("SELECT * FROM wb_data_plans WHERE run_id=?", (identifier,)).fetchone()
    plan = {**draft["plan"], "group_by": ["region"], "metrics": [{"column": "amount", "label": "销售额"}], "chart": "bar"}
    revised = client.post(f"/api/workbench/data-plans/{identifier}/revise", headers=headers, json={"revision": 1, "plan": plan})
    assert revised.status_code == 200, revised.text
    confirmed = client.post(f"/api/workbench/data-plans/{identifier}/confirm", headers=headers, json={"revision": 2, "plan_hash": revised.json()["plan_hash"]})
    assert confirmed.status_code == 200, confirmed.text
    monkeypatch.setenv("AGENT_DATABASE_URL", os.environ["PG_TEST_WORKER_URL"])
    restarted, handle = build_graph("unused")
    try:
        assert tick(restarted)
    finally:
        handle.close()
    monkeypatch.setenv("AGENT_DATABASE_URL", os.environ["PG_TEST_API_URL"])
    detail = client.get(f"/api/workbench/tasks/{identifier}", headers=headers).json()
    assert detail["status"] == "completed", detail
    assert len(detail["artifacts"]) == 4
    versions = client.get("/api/workbench/datasets", headers=headers).json()["items"]
    assert len(versions) == 1
    dataset = client.get(f"/api/workbench/datasets/{versions[0]['id']}", headers=headers).json()
    assert dataset["verification"] == "verified"
    assert dataset["compatibility"] == "native"
    with connection(Principal(tenant, "local-operator", "self")) as db:
        rows = db.execute("SELECT * FROM wb_dataset_versions WHERE run_id=?", (identifier,)).fetchall()
        assert len(rows) == 1
        assert json.loads(rows[0]["manifest"])["row_count"] == 3
    for other in (Principal(str(uuid.uuid4()), "local-operator"), Principal(tenant, "another-member", "self")):
        with connection(other) as db:
            assert not db.execute("SELECT * FROM wb_dataset_versions WHERE run_id=?", (identifier,)).fetchall()

