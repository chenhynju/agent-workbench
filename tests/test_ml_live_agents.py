"""Opt-in actual existing team model route; no mocked completion proves this test."""
import json
import os
import re
import sqlite3
from pathlib import Path
from types import SimpleNamespace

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
def test_real_complete_plan_revision_and_confirmation(dataset_client, monkeypatch):
    client, root = dataset_client
    live_configuration(monkeypatch)
    version, _ = cleaned_fixture(root)
    goal = ("这是合成数据回归验收：一行代表一个独立样本，预测时点为y测量之前。"
            "目标y的单位是CNY，标签定义为synthetic measured outcome（原样保留）；x和category在预测前已知，"
            "只使用这两个特征。样本独立，使用random划分，主要指标mae；"
            "候选linear、tree、forest，另加Dummy，总拟合不超过4，CPU内存512MB，墙钟120秒。"
            "请生成完整可确认方案，不推断额外业务事实或声称生产可用。")
    pending = request(client, "POST", "/api/workbench/experiments/proposals", {"version_id": version, "goal": goal}, key="live-complete-plan-001")
    assert tick("live-complete-planner")
    proposal = request(client, "GET", f"/api/workbench/experiments/proposals/{pending['id']}")
    assert proposal["status"] == "ready", proposal
    plan = proposal["result"]["proposal"]["plan"]
    saved = request(client, "POST", "/api/workbench/experiments/plans", {"plan": plan}, key="live-plan-save-001")
    plan["goal"] += "；报告明确标记合成验证。"
    revised = request(client, "POST", f"/api/workbench/experiments/plans/{saved['id']}/revise", {"plan": plan, "expected_revision": 1}, key="live-plan-revise-001")
    assert revised["revision"] == 2 and revised["plan_hash"] != saved["plan_hash"]
    confirmed = request(client, "POST", f"/api/workbench/experiments/plans/{saved['id']}/confirm", {"expected_revision": 2, "plan_hash": revised["plan_hash"]})
    assert confirmed["confirmed_hash"] == revised["plan_hash"]
    Path(".test-runs/ml-real-complete-plan.json").write_text(json.dumps({"proposal": proposal, "confirmed": confirmed}, ensure_ascii=False, indent=2), encoding="utf-8")


@pytest.mark.skipif(os.getenv("ML_REAL_TEAM") != "1", reason="explicit existing live model qualification")
def test_real_reportwriter_review_and_office_from_saved_actual_test(monkeypatch, tmp_path):
    directory = next(Path(".test-runs/ml-full-vertical-fixed-20261015").glob("*/test.db")).resolve().parent
    evidence = json.loads(Path(".test-runs/ml-real-vertical.json").read_text(encoding="utf-8"))
    monkeypatch.delenv("AGENT_DATABASE_URL", raising=False)
    # Copy the historical synthetic database; preserve original proof unchanged.
    with sqlite3.connect(directory / "test.db") as source, sqlite3.connect(tmp_path / "report.db") as target:
        source.backup(target)
        expires = target.execute("SELECT MIN(expires_at) FROM wb_data_governance_revisions").fetchone()[0]
    from app.workbench.data import governance
    # Only governance interprets the historical fixture at its valid time.
    # Signing, provider calls, leases and runtime budgets keep real wall clocks.
    monkeypatch.setattr(governance, "time", SimpleNamespace(time=lambda: expires - 1))
    monkeypatch.setenv("AGENT_DB", str(tmp_path / "report.db"))
    monkeypatch.setenv("WORKBENCH_DIR", str(directory / "files"))
    monkeypatch.setenv("AGENT_AUTH_MODE", "bridge")
    monkeypatch.setenv("AGENT_BRIDGE_SECRET", SECRET)
    live_configuration(monkeypatch)
    with TestClient(app) as client:
        pending = request(client, "POST", f"/api/workbench/experiments/jobs/{evidence['test']['id']}/report", key="live-report-bound-evidence-002")
        assert tick("live-report-worker")
        report = request(client, "GET", f"/api/workbench/experiments/proposals/{pending['id']}")
        assert report["status"] == "ready", report
        assert report["result"]["review"]["accepted"] and report["result"]["office"]["status"] == "generated"
        assert {file["name"] for file in report["result"]["office"]["files"]} == {"document.docx", "presentation.pptx", "workbook.xlsx", "report.md"}
    with connection() as db:
        calls = [dict(r) for r in db.execute("SELECT stage,provider,model,status,charged_tokens,usage_known FROM model_calls WHERE run_id=?", (pending["id"],)).fetchall()]
    assert {row["stage"] for row in calls} == {"ml_reportwriter", "ml_reviewer"} and all(row["status"] == "succeeded" and row["charged_tokens"] > 0 for row in calls)
    Path(".test-runs/ml-real-reportwriter.json").write_text(json.dumps({"report": report, "calls": calls}, ensure_ascii=False, indent=2), encoding="utf-8")
