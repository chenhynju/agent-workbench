import base64
import json
import uuid
import zipfile
from decimal import Decimal

import openpyxl
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api import app
from app.graph import build_graph
from app.store import connection
from app.workbench.data.contracts import DataPlan, Source
from app.workbench.data.engine import execute
from app.workbench.data.readers import read_source
from app.workbench.data.workbook import generate
from app.worker import tick


@pytest.fixture
def tables(tmp_path):
    first = tmp_path / "one.csv"
    first.write_text(
        "id,region,amount,date\n001,A,10.05,2026-09-01\n002,A,20.10,2026-09-02\n002,A,20.10,2026-09-02\n003,B,7.25,2026-09-03\nbad,C,oops,2026-09-04\n",
        encoding="utf-8",
    )
    second = tmp_path / "two.csv"
    second.write_text("id,region,amount,date\n004,B,1.50,2026-09-05\n", encoding="utf-8")
    plan = {
        "title": "销售统计",
        "sources": [{"index": 0}, {"index": 1}],
        "operations": [
            {"op": "dedupe", "keys": ["id"], "keep": "first"},
            {"op": "cast", "column": "amount", "dtype": "decimal", "on_error": "quarantine"},
            {"op": "date", "column": "date", "date_format": "%Y-%m-%d"},
        ],
        "group_by": ["region"],
        "metrics": [{"column": "amount", "label": "销售额", "aggregation": "sum"}],
        "chart": "bar",
    }
    return [first, second], plan


def test_clean_merge_exact_totals_native_chart_and_formula(tables, tmp_path):
    paths, plan = tables
    result = execute(paths, plan)
    assert result["input_rows"] == 6 and result["output_rows"] == 4
    assert [row["id"] for row in result["rows"]] == ["001", "002", "003", "004"]
    assert {row["region"]: Decimal(row["销售额"]) for row in result["report"]} == {
        "A": Decimal("30.15"),
        "B": Decimal("8.75"),
    }
    assert result["controls"][0]["source_total"] == "38.90"
    assert len(result["issues"]) == 3
    output = generate(result, plan, tmp_path / "outputs")
    assert output["validation"]["acceptance"] == "awaiting_compatibility"
    book = openpyxl.load_workbook(tmp_path / "outputs/report.xlsx", data_only=False)
    assert book["清洗明细"]["A2"].value == "001"
    assert book["清洗明细"]["C2"].value == 10.05
    assert book["清洗明细"]["D2"].is_date
    assert len(book["图表"]._charts) == 1
    assert book["汇总"]["B5"].value == "=SUM(B2:B3)"
    book.close()
    cached = openpyxl.load_workbook(tmp_path / "outputs/report.xlsx", data_only=True)
    assert cached["汇总"]["B5"].value == pytest.approx(38.90)
    cached.close()
    with zipfile.ZipFile(tmp_path / "outputs/report.xlsx") as archive:
        assert "xl/charts/chart1.xml" in archive.namelist()
    data = json.loads((tmp_path / "outputs/dataset.json").read_text(encoding="utf-8"))
    assert len(data["rows"]) == 4


def test_mark_does_not_delete_and_duplicate_join_does_not_inflate(tables, tmp_path):
    paths, plan = tables
    plan["operations"][0]["keep"] = "mark"
    assert execute(paths, plan)["output_rows"] == 5
    right = tmp_path / "lookup.csv"
    right.write_text("region,owner\nA,Amy\nA,Bob\n", encoding="utf-8")
    plan["sources"] = [{"index": 0}]
    plan["join"] = {"source": {"index": 1}, "left_keys": ["region"], "right_keys": ["region"]}
    with pytest.raises(ValueError, match="右表键"):
        execute([paths[0], right], plan)


def test_join_unmatched_and_missing_metrics_are_visible(tables, tmp_path):
    paths, plan = tables
    right = tmp_path / "lookup.csv"
    right.write_text("region,owner\nA,Amy\n", encoding="utf-8")
    plan["sources"] = [{"index": 0}]
    plan["join"] = {"source": {"index": 1}, "left_keys": ["region"], "right_keys": ["region"]}
    result = execute([paths[0], right], plan)
    assert any(issue["reason"] == "join_unmatched" for issue in result["issues"])
    assert any(row["owner"] is None for row in result["rows"])
    nulls = tmp_path / "nulls.csv"
    nulls.write_text("region,value\nA,\nA,0\n", encoding="utf-8")
    minimal = {
        "title": "Missing",
        "sources": [{"index": 0}],
        "group_by": ["region"],
        "metrics": [{"column": "value", "label": "值"}],
        "chart": "none",
    }
    with pytest.raises(ValueError, match="缺失值"):
        execute([nulls], minimal)
    minimal["metrics"][0]["missing_policy"] = "omit"
    assert execute([nulls], minimal)["report"][0]["值"] == "0.00"


@pytest.mark.parametrize("contents", ["a,a\n1,2\n", "a,b\n1\n", "a,b\n"])
def test_invalid_csv_not_silently_normalized(tmp_path, contents):
    path = tmp_path / "invalid.csv"
    path.write_text(contents, encoding="utf-8")
    with pytest.raises(ValueError):
        read_source(path, Source(index=0))


def test_hidden_protected_formula_and_merged_excel_rejected(tmp_path):
    path = tmp_path / "input.xlsx"
    for mode in ["hidden", "protected", "formula", "merged"]:
        book = openpyxl.Workbook()
        sheet = book.active
        sheet.append(["id", "amount"])
        sheet.append(["001", 2])
        if mode == "hidden":
            sheet.row_dimensions[2].hidden = True
        if mode == "protected":
            sheet.protection.sheet = True
        if mode == "formula":
            sheet["B2"] = "=1+1"
        if mode == "merged":
            sheet.merge_cells("A1:B1")
        book.save(path)
        with pytest.raises(ValueError):
            read_source(path, Source(index=0))
    book = openpyxl.Workbook()
    book.active.append(["id", "amount"])
    book.active.append(["001", 2])
    book.save(path)
    columns, rows = read_source(path, Source(index=0))
    assert columns == ["id", "amount"] and rows[0]["id"] == "001"


def test_untrusted_plan_and_zero_denominator(tables):
    paths, plan = tables
    for invalid in [
        {"op": "eval", "column": "amount"},
        {"op": "dedupe"},
        {"op": "date", "column": "date", "date_format": "%y-%m-%d"},
    ]:
        with pytest.raises(ValidationError):
            DataPlan.model_validate({**plan, "operations": [invalid]})
    plan["operations"] = [
        {"op": "derive", "target": "x", "left": "amount", "right": "amount", "arithmetic": "divide"}
    ]
    with pytest.raises(ValueError):
        execute(paths, plan)


def test_formula_text_is_not_executed_and_machine_data_retains_it(tmp_path):
    path = tmp_path / "text.csv"
    path.write_text('id,note\n001,"=HYPERLINK(""https://example.com"")"\n', encoding="utf-8")
    plan = {"title": "清洗", "sources": [{"index": 0}], "chart": "none"}
    output = generate(execute([path], plan), plan, tmp_path / "out")
    assert output["validation"]["wps"] == "not_run"
    book = openpyxl.load_workbook(tmp_path / "out/report.xlsx")
    assert book["清洗明细"]["B2"].data_type == "s"
    book.close()
    assert "'=HYPERLINK" in (tmp_path / "out/cleaned.csv").read_text(encoding="utf-8-sig")
    assert json.loads((tmp_path / "out/dataset.json").read_text(encoding="utf-8"))["rows"][0][
        "note"
    ].startswith("=HYPERLINK")


def test_explicit_date_alias_is_normalized_without_guessing(tables):
    paths, plan = tables
    plan["operations"][-1]["date_format"] = "YYYY-MM-DD"
    typed = DataPlan.model_validate(plan)
    assert typed.operations[-1].date_format == "%Y-%m-%d"
    assert execute(paths, typed.model_dump())["rows"][0]["date"] == "2026-09-01"
    plan["operations"][-1]["date_format"] = "DD-MM-YY"
    with pytest.raises(ValidationError, match="日期格式"):
        DataPlan.model_validate(plan)


def test_business_source_label_keeps_value_and_native_table(tmp_path):
    source = tmp_path / "source.csv"
    source.write_text("来源行,region,value\n业务编号,A,1\n", encoding="utf-8")
    plan = {"title": "来源定位", "sources": [{"index": 0}], "chart": "none"}
    generate(execute([source], plan), plan, tmp_path / "out")
    book = openpyxl.load_workbook(tmp_path / "out/report.xlsx")
    assert book["清洗明细"]["A1"].value == "来源行"
    assert book["清洗明细"]["A2"].value == "业务编号"
    assert book["清洗明细"]["D1"].value == "处理来源行"
    assert len(book["清洗明细"].tables) == 1
    book.close()


@pytest.fixture
def client_data(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_DB", str(tmp_path / "database.db"))
    monkeypatch.setenv("WORKBENCH_DIR", str(tmp_path / "files"))
    monkeypatch.setenv("AGENT_TOKEN", "test-data-token-with-sufficient-length")
    monkeypatch.setenv("AGENT_AUTH_MODE", "token")
    monkeypatch.setenv("AGENT_MODE", "demo")
    monkeypatch.setenv("AGENT_TENANT", "one")
    monkeypatch.delenv("AGENT_DATABASE_URL", raising=False)
    with TestClient(app) as client:
        yield client, {"Authorization": "Bearer test-data-token-with-sufficient-length"}, tmp_path


def test_plan_review_confirm_idempotency_and_tenant_boundary(client_data, monkeypatch):
    client, headers, root = client_data
    asset = client.post(
        "/api/workbench/assets",
        headers=headers,
        json={"name": "data.csv", "content": base64.b64encode(b"region,value\nA,10\nB,20\n").decode()},
    ).json()
    payload = {"goal": "统计销售", "assets": [asset["id"]], "kind": "analysis", "outputs": ["xlsx"]}
    key = {**headers, "Idempotency-Key": str(uuid.uuid4())}
    response = client.post("/api/workbench/data-plans", headers=key, json=payload)
    assert response.status_code == 202, response.text
    identifier = response.json()["id"]
    graph, checkpoint = build_graph(str(root / "checkpoints.db"))
    try:
        assert tick(graph)
        draft = client.get(f"/api/workbench/data-plans/{identifier}", headers=headers).json()
        assert draft["status"] == "waiting_confirmation"
        assert not client.get(f"/api/workbench/tasks/{identifier}", headers=headers).json()["artifacts"]
        changed = {
            **draft["plan"],
            "group_by": ["region"],
            "metrics": [{"column": "value", "label": "销售额"}],
            "chart": "bar",
        }
        revision = client.post(
            f"/api/workbench/data-plans/{identifier}/revise",
            headers=headers,
            json={"revision": 1, "plan": changed},
        )
        assert revision.status_code == 200, revision.text
        assert (
            client.post(
                f"/api/workbench/data-plans/{identifier}/confirm",
                headers=headers,
                json={"revision": 1, "plan_hash": draft["plan_hash"]},
            ).status_code
            == 409
        )
        confirm = {"revision": 2, "plan_hash": revision.json()["plan_hash"]}
        assert (
            client.post(
                f"/api/workbench/data-plans/{identifier}/confirm", headers=headers, json=confirm
            ).status_code
            == 200
        )
        assert (
            client.post(
                f"/api/workbench/data-plans/{identifier}/confirm", headers=headers, json=confirm
            ).status_code
            == 200
        )
        assert tick(graph)
        detail = client.get(f"/api/workbench/tasks/{identifier}", headers=headers).json()
        assert detail["status"] == "completed", detail
        assert detail["result"]["acceptance"] == "awaiting_compatibility"
        assert len(detail["artifacts"]) == 4
        versions = client.get("/api/workbench/datasets", headers=headers).json()["items"]
        assert len(versions) == 1
        dataset = client.get(f"/api/workbench/datasets/{versions[0]['id']}", headers=headers).json()
        assert dataset["verification"] == "verified"
        assert dataset["compatibility"] == "native"
        assert dataset["office_compatibility"] == "awaiting_compatibility"
        assert client.post("/api/workbench/data-plans", headers=key, json=payload).json()["id"] == identifier
        with connection() as db:
            assert (
                db.execute(
                    "SELECT count(*) FROM wb_dataset_versions WHERE run_id=?", (identifier,)
                ).fetchone()[0]
                == 1
            )
        monkeypatch.setenv("AGENT_TENANT", "two")
        assert client.get(f"/api/workbench/data-plans/{identifier}", headers=headers).status_code == 404
        assert (
            client.get(
                f"/api/workbench/artifacts/{detail['artifacts'][0]['id']}", headers=headers
            ).status_code
            == 404
        )
    finally:
        checkpoint.close()


def test_cancelled_plan_cannot_be_confirmed(client_data):
    client, headers, root = client_data
    asset = client.post(
        "/api/workbench/assets",
        headers=headers,
        json={"name": "data.csv", "content": base64.b64encode(b"a\n1\n").decode()},
    ).json()
    identifier = client.post(
        "/api/workbench/data-plans",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={"goal": "清洗数据", "assets": [asset["id"]], "kind": "analysis", "outputs": ["xlsx"]},
    ).json()["id"]
    graph, checkpoint = build_graph(str(root / "checkpoints.db"))
    try:
        assert tick(graph)
        draft = client.get(f"/api/workbench/data-plans/{identifier}", headers=headers).json()
        assert client.post(f"/api/workbench/tasks/{identifier}/cancel", headers=headers).status_code == 200
        assert (
            client.post(
                f"/api/workbench/data-plans/{identifier}/confirm",
                headers=headers,
                json={"revision": 1, "plan_hash": draft["plan_hash"]},
            ).status_code
            == 409
        )
    finally:
        checkpoint.close()
