import base64
import uuid

import pytest
from fastapi.testclient import TestClient

from app.api import app
from app.graph import build_graph
from app.workbench.contracts import WorkPlan
from app.workbench.runner import analyze, extract, render, validate_formula
from app.worker import tick


@pytest.fixture
def wb(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_DB", str(tmp_path / "test.db"))
    monkeypatch.setenv("WORKBENCH_DIR", str(tmp_path / "files"))
    monkeypatch.setenv("AGENT_TOKEN", "workbench-test-token-long-enough")
    monkeypatch.setenv("AGENT_AUTH_MODE", "token")
    monkeypatch.setenv("AGENT_MODE", "demo")
    monkeypatch.setenv("AGENT_TENANT", "org-a")
    monkeypatch.delenv("AGENT_DATABASE_URL", raising=False)
    with TestClient(app) as client:
        yield client, {"Authorization": "Bearer workbench-test-token-long-enough"}, tmp_path


def test_upload_task_download_tenant_and_idempotency(wb, monkeypatch):
    client, headers, path = wb
    asset = client.post(
        "/api/workbench/assets",
        headers=headers,
        json={"name": "sales.csv", "content": base64.b64encode(b"region,revenue\nA,10\nB,20\n").decode()},
    )
    assert asset.status_code == 201, asset.text
    body = {"goal": "Generate office report", "assets": [asset.json()["id"]], "outputs": ["docx"]}
    key = {**headers, "Idempotency-Key": str(uuid.uuid4())}
    task = client.post("/api/workbench/tasks", headers=key, json=body)
    assert task.status_code == 202, task.text
    assert client.post("/api/workbench/tasks", headers=key, json=body).json()["id"] == task.json()["id"]
    graph, handle = build_graph(str(path / "checkpoints.db"))
    try:
        assert tick(graph)
    finally:
        handle.close()
    detail = client.get(f"/api/workbench/tasks/{task.json()['id']}", headers=headers).json()
    assert detail["status"] == "completed"
    artifact = next(item for item in detail["artifacts"] if item["name"].endswith(".docx"))
    assert client.get(f"/api/workbench/artifacts/{artifact['id']}", headers=headers).status_code == 200
    assert client.get(f"/api/runs/{task.json()['id']}", headers=headers).status_code == 404
    monkeypatch.setenv("AGENT_TENANT", "org-b")
    assert client.get(f"/api/workbench/artifacts/{artifact['id']}", headers=headers).status_code == 404
    assert (
        client.post(
            "/api/workbench/tasks", headers={**headers, "Idempotency-Key": str(uuid.uuid4())}, json=body
        ).status_code
        == 404
    )


def test_untrusted_files_and_formulas(wb):
    client, headers, _ = wb
    for name, contents in [("secret.exe", b"hi"), ("wrong.xlsx", b"not an Excel"), ("bad.csv", b"")]:
        assert (
            client.post(
                "/api/workbench/assets",
                headers=headers,
                json={"name": name, "content": base64.b64encode(contents).decode()},
            ).status_code
            == 422
        )
    for formula in [
        '=WEBSERVICE("https://example.com")',
        '=HYPERLINK("http://example.com")',
        "='[secret.xlsx]Sheet1'!A1",
    ]:
        with pytest.raises(ValueError):
            validate_formula(formula)
    validate_formula("=SUM(A1:A3)")


def test_actual_data_analysis_and_reproducible_code(tmp_path):
    source = tmp_path / "source.csv"
    source.write_text("region,revenue\nA,10\nA,20\nB,7\n", encoding="utf-8")
    plan = {
        "group_by": ["region"],
        "value": "revenue",
        "aggregation": "sum",
        "chart": "bar",
        "y": "sum_revenue",
        "title": "Sales",
    }
    result = analyze(source, plan, tmp_path)
    assert {row["region"]: row["revenue"] for row in result["table"]} == {"A": 30, "B": 7}
    assert result["statistics"]["revenue"]["mean"] == pytest.approx(37 / 3)
    assert (tmp_path / "chart.png").stat().st_size > 1000
    import numpy as np
    from PIL import Image

    pixels = np.asarray(Image.open(tmp_path / "chart.png").convert("RGB"), dtype=int)
    assert int(np.sum(pixels.max(axis=2) - pixels.min(axis=2) > 25)) > 10000
    assert "from app" not in (tmp_path / "analysis.py").read_text(encoding="utf-8")
    compile((tmp_path / "analysis.py").read_text(encoding="utf-8"), "analysis.py", "exec")


def test_office_source_edits_preserve_other_content(tmp_path):
    from docx import Document

    source = tmp_path / "input.docx"
    document = Document()
    document.add_paragraph("Keep this paragraph")
    document.add_paragraph("Old text")
    document.save(source)
    plan = WorkPlan(
        title="Edit", summary="", edits=[{"op": "replace_text", "find": "Old text", "replace": "New text"}]
    )
    render(plan.model_dump(), ["docx"], tmp_path, [str(source)])
    result = Document(tmp_path / "document.docx")
    assert [p.text for p in result.paragraphs] == ["Keep this paragraph", "New text"]


def test_pdf_bookmark_and_page_extraction(tmp_path):
    from pypdf import PdfWriter

    source = tmp_path / "source.pdf"
    writer = PdfWriter()
    writer.add_blank_page(500, 500)
    writer.add_outline_item("Chapter 1", 0)
    with source.open("wb") as stream:
        writer.write(stream)
    profile = extract(source)
    assert profile["outline"][0]["title"] == "Chapter 1"
    assert profile["outline"][0]["page"] == 1
    assert profile["scanned"] is True


def test_vba_is_source_not_executed(tmp_path):
    plan = WorkPlan(
        title="Macro", summary="Source", vba='Option Explicit\nSub Example()\n MsgBox "Test"\nEnd Sub'
    )
    result = render(plan.model_dump(), ["vba"], tmp_path, [])
    assert "module.bas" in result["files"]
    assert "未通过" in " ".join(result["warnings"])
    assert (tmp_path / "VBA-README.md").exists()
