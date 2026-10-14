"""Opt-in actual existing team model route; no mocked completion proves this test."""
import json
import os
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api import app
from app.store import connection
from app.workbench.ml.planning_worker import tick
from tests.test_bridge import SECRET
from tests.test_ml_vertical import cleaned_fixture, request

pytest_plugins = ["tests.test_dataset_versions"]


def live_configuration(monkeypatch):
    allowed = {"MODEL_PROVIDER", "DEFAULT_MODEL", "OPENAI_API_KEY", "OPENAI_BASE_URL", "DEEPSEEK_API_KEY", "DEEPSEEK_BASE_URL"}
    entries = {}
    for line in (Path(__file__).resolve().parents[1] / ".env").read_text(encoding="utf-8-sig").splitlines():
        match = re.match(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$", line)
        if match:
            value = match[2].strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            else:
                value = value.split(" #", 1)[0].strip()
            entries[match[1]] = value
    for name, value in entries.items():
        if value is not None and (name in allowed or name.startswith(("PLANNER_", "REVIEWER_", "WRITER_", "MODEL_"))):
            monkeypatch.setenv(name, value)
    monkeypatch.setenv("AGENT_MODE", "live")


@pytest.mark.skipif(os.getenv("ML_REAL_TEAM") != "1", reason="explicit existing live model qualification")
def test_real_planner_reviewer_and_necessary_questions(dataset_client, monkeypatch):
    client, root = dataset_client
    live_configuration(monkeypatch)
    version, _ = cleaned_fixture(root)
    missing = request(client, "POST", "/api/workbench/experiments/proposals", {"version_id": version, "goal": "帮我预测y；样本单位和预测时点暂未确定，请先追问。"}, key="live-necessary-question-001")
    assert tick("live-role-worker")
    proposal = request(client, "GET", f"/api/workbench/experiments/proposals/{missing['id']}")
    assert proposal["status"] == "needs_input", proposal
    assert proposal["result"]["proposal"]["questions"] and not proposal["result"]["review"]["accepted"]
    with connection() as db:
        calls = [dict(r) for r in db.execute("SELECT stage,provider,model,status,charged_tokens,usage_known FROM model_calls WHERE run_id=?", (missing["id"],)).fetchall()]
    assert {row["stage"] for row in calls} == {"ml_planner", "ml_reviewer"}
    assert all(row["status"] == "succeeded" and row["charged_tokens"] > 0 for row in calls), calls
    events = [json.loads(row["detail"]) for row in proposal["events"] if row["stage"] == "ml_handoff"]
    assert any(e.get("from") == "Planner" and e.get("to") == "Reviewer" for e in events)
    Path(".test-runs/ml-real-team-questions.json").write_text(json.dumps({"proposal": proposal, "calls": calls}, ensure_ascii=False, indent=2), encoding="utf-8")


@pytest.mark.skipif(os.getenv("ML_REAL_TEAM") != "1", reason="explicit existing live model qualification")
def test_real_reportwriter_review_and_office_from_saved_actual_test(monkeypatch):
    directory = next(Path(".test-runs/ml-full-vertical-fixed-20261015").glob("*/test.db")).resolve().parent
    evidence = json.loads(Path(".test-runs/ml-real-vertical.json").read_text(encoding="utf-8"))
    monkeypatch.delenv("AGENT_DATABASE_URL", raising=False)
    monkeypatch.setenv("AGENT_DB", str(directory / "test.db"))
    monkeypatch.setenv("WORKBENCH_DIR", str(directory / "files"))
    monkeypatch.setenv("AGENT_AUTH_MODE", "bridge")
    monkeypatch.setenv("AGENT_BRIDGE_SECRET", SECRET)
    live_configuration(monkeypatch)
    with TestClient(app) as client:
        pending = request(client, "POST", f"/api/workbench/experiments/jobs/{evidence['test']['id']}/report", key="live-report-existing-test-001")
        assert tick("live-report-worker")
        report = request(client, "GET", f"/api/workbench/experiments/proposals/{pending['id']}")
        assert report["status"] == "ready", report
        assert report["result"]["review"]["accepted"] and report["result"]["office"]["status"] == "generated"
        assert {file["name"] for file in report["result"]["office"]["files"]} == {"document.docx", "presentation.pptx", "workbook.xlsx", "report.md"}
    with connection() as db:
        calls = [dict(r) for r in db.execute("SELECT stage,provider,model,status,charged_tokens,usage_known FROM model_calls WHERE run_id=?", (pending["id"],)).fetchall()]
    assert {row["stage"] for row in calls} == {"ml_reportwriter", "ml_reviewer"} and all(row["status"] == "succeeded" and row["charged_tokens"] > 0 for row in calls)
    Path(".test-runs/ml-real-reportwriter.json").write_text(json.dumps({"report": report, "calls": calls}, ensure_ascii=False, indent=2), encoding="utf-8")
