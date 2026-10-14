import importlib.util
import json
import sys
import time
import uuid
from pathlib import Path

from fastapi.testclient import TestClient
from test_bridge import SECRET, signed

from app.api import app
from app.monitor_rules import evaluate
from app.operations import snapshot_for
from app.telemetry import safe_event


def test_logs_never_accept_credentials_or_business_payload():
    row = safe_event(
        "model_call",
        run_id=str(uuid.uuid4()),
        prompt="private business text",
        password="private-password",
        api_key="sk-private-key",
        error_code="sk-actual-key",
        duration_ms=25,
    )
    assert not {"prompt", "password", "api_key", "error_code"} & row.keys()
    assert row["duration_ms"] == 25


def test_operations_scope_and_tenant_filter(tmp_path, monkeypatch):
    file = tmp_path / "snapshot.json"
    file.write_text(
        json.dumps(
            {
                "generated_at": time.time(),
                "metrics": {"cpu_percent": 12, "api_key": "private"},
                "alerts": [
                    {"id": "mine", "tenant": "org-a"},
                    {"id": "other", "tenant": "org-b"},
                    {"id": "shared", "tenant": None},
                ],
                "alert_events": [],
                "logs": [
                    {"id": "mine", "tenant": "org-a", "prompt": "private"},
                    {"id": "other", "tenant": "org-b"},
                ],
            }
        )
    )
    monkeypatch.setenv("MONITOR_SNAPSHOT_PATH", str(file))
    data = snapshot_for("org-a")
    assert [a["id"] for a in data["alerts"]] == ["mine", "shared"]
    assert data["logs"] == [{"id": "mine", "tenant": "org-a"}]
    assert data["metrics"] == {"cpu_percent": 12}
    monkeypatch.setenv("AGENT_DB", str(tmp_path / "work.db"))
    monkeypatch.setenv("AGENT_AUTH_MODE", "bridge")
    monkeypatch.setenv("AGENT_BRIDGE_SECRET", SECRET)
    monkeypatch.setenv("AGENT_MODE", "demo")
    with TestClient(app) as client:
        assert (
            client.request(
                "GET", "/api/operations", **signed("GET", "/api/operations", scopes=["agent:manage"])
            ).status_code
            == 403
        )
        response = client.request(
            "GET", "/api/operations", **signed("GET", "/api/operations", scopes=["agent:observe"])
        )
        assert response.status_code == 200 and len(response.json()["alerts"]) == 2


def test_alert_debounce_recovery_and_persistent_history(tmp_path):
    spec = importlib.util.spec_from_file_location(
        "monitor_agent_test", Path(__file__).parents[1] / "scripts/monitor-agent.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    collector = module.Collector(tmp_path / "monitor")
    condition = [
        {"rule": "worker_count_low", "severity": "critical", "summary": "Workers degraded", "tenant": None}
    ]
    try:
        collector.record_alerts(condition * 2, 100)
        assert collector.db.execute("SELECT count(*) FROM alert_events").fetchone()[0] == 0
        collector.record_alerts(condition, 115)
        collector.record_alerts(condition, 130)
        assert collector.db.execute("SELECT count(*) FROM alert_events").fetchone()[0] == 1
        collector.record_alerts([], 145)
        collector.record_alerts([], 160)
        history = [
            json.loads(r["payload"])["event"]
            for r in collector.db.execute("SELECT payload FROM alert_events ORDER BY ts")
        ]
        assert history == ["alert_firing", "alert_resolved"]
        collector.ingest(
            "worker",
            json.dumps({"event": "model_call", "ts": 100, "run_id": str(uuid.uuid4()), "prompt": "private"}),
        )
        payload = json.loads(collector.db.execute("SELECT payload FROM logs").fetchone()[0])
        assert "prompt" not in payload
    finally:
        collector.db.close()
        for handler in list(collector.logger.handlers):
            handler.close()
            collector.logger.removeHandler(handler)


def test_rules_include_degraded_worker_and_unconfirmed_cost():
    metrics = {
        "console_ready": True,
        "execution_ready": True,
        "public_ready": True,
        "database_ready": True,
        "workers_alive": 1,
        "workers_expected": 2,
        "backup_age_hours": 1,
    }
    business = {"uncertain_models": [{"tenant": "org", "run_id": "run", "error_code": "transport_timeout"}]}
    rules = {a["rule"] for a in evaluate(metrics, business)}
    assert rules == {"worker_count_low", "model_outcome_unknown"}


def test_cuid_identity_preserved_without_accepting_secrets():
    cuid = "c" + "0" * 24
    assert len(cuid) == 25
    data = safe_event("model_call", tenant=cuid, actor=cuid, run_id=str(uuid.uuid4()))
    assert data["tenant"] == cuid and data["actor"] == cuid
    bad = safe_event("model_call", tenant="tvly-private-key", actor="sk-private-key")
    assert bad["tenant"] == "invalid-tenant" and "actor" not in bad


def test_self_visibility_hides_other_members(tmp_path, monkeypatch):
    file = tmp_path / "snapshot.json"
    file.write_text(json.dumps({"generated_at":time.time(),"metrics":{},"alerts":[],"logs":[
        {"id":"own","tenant":"org","actor":"me"},{"id":"other","tenant":"org","actor":"someone"},
        {"id":"infra","tenant":None}]}))
    monkeypatch.setenv("MONITOR_SNAPSHOT_PATH",str(file))
    assert [r["id"] for r in snapshot_for("org","me","self")["logs"]] == ["own","infra"]
