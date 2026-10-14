import hashlib
import json
import uuid

import pytest
from fastapi.testclient import TestClient

from app.api import app
from app.security import report_digest
from app.store import connection
from app.workbench.data.datasets import DatasetInvalid, logical_hash, machine_schema, validate_machine
from tests.test_bridge import SECRET, signed


@pytest.fixture
def dataset_client(tmp_path, monkeypatch):
    monkeypatch.delenv("AGENT_DATABASE_URL", raising=False)
    monkeypatch.setenv("AGENT_DB", str(tmp_path / "test.db"))
    monkeypatch.setenv("WORKBENCH_DIR", str(tmp_path / "files"))
    monkeypatch.setenv("AGENT_AUTH_MODE", "bridge")
    monkeypatch.setenv("AGENT_BRIDGE_SECRET", SECRET)
    monkeypatch.setenv("AGENT_MODE", "demo")
    with TestClient(app) as client:
        yield client, tmp_path / "files"


def publish_fixture(root, legacy=False, owner="writer", tenant="org-a"):
    root.mkdir(exist_ok=True)
    run, asset, version, output = [str(uuid.uuid4()) for _ in range(4)]
    rows = [{"id": "001", "value": "12.50", "note": "=untrusted", "__wb_row_id": "0:2"},
            {"id": "002", "value": None, "note": None, "__wb_row_id": "0:3"}]
    # Explicit fixed v1 serialization reference, not calling the production hash helper.
    digest = hashlib.sha256(json.dumps(rows, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    data = {"columns": ["id", "value", "note"], "numeric_columns": ["value"], "date_columns": [],
            "rows": rows, "content_hash": digest}
    path = root / f"{output}.json"
    content = json.dumps(data, ensure_ascii=False, indent=2).encode()
    path.write_bytes(content)
    file_sha = hashlib.sha256(content).hexdigest()
    plan = {"title": "测试清洗", "sources": [{"index": 0}], "chart": "none"}
    plan_hash = report_digest(plan)
    manifest = {"artifact": "dataset.json", "content_hash": digest, "row_count": 2,
                "input_assets": [{"id": asset, "sha256": "a" * 64}], "plan_hash": plan_hash}
    if not legacy:
        manifest.update(machine_artifact_id=output, file_sha256=file_sha, schema=machine_schema(data),
                        schema_hash=report_digest(machine_schema(data)))
    with connection() as db:
        db.execute("INSERT INTO runs(id,tenant,request_key,input,requester,status,workflow_version) VALUES(?,?,?,?,?,'completed',4)",
                   (run, tenant, run, "{}", owner))
        db.execute("INSERT INTO wb_assets(id,tenant,owner,name,path,sha256,size,profile) VALUES(?,?,?,?,?,?,?,?)",
                   (asset, tenant, owner, "raw.csv", str(root / "raw.csv"), "a" * 64, 12, "{}"))
        db.execute("INSERT INTO wb_outputs(id,run_id,name,path,mime,sha256,size,validation) VALUES(?,?,?,?,?,?,?,?)",
                   (output, run, "dataset.json", str(path), "application/json", file_sha, len(content), "{}"))
        db.execute("INSERT INTO wb_data_plans(run_id,tenant,owner,payload,payload_hash,confirmed_hash,status,expires) VALUES(?,?,?,?,?,?,'completed',0)",
                   (run, tenant, owner, json.dumps(plan), plan_hash, plan_hash))
        db.execute("INSERT INTO wb_dataset_versions(id,run_id,tenant,owner,content_hash,manifest) VALUES(?,?,?,?,?,?)",
                   (version, run, tenant, owner, digest, json.dumps(manifest)))
    return version, path, data


def read(client, path, **claims):
    return client.request("GET", path, **signed("GET", path, scopes=["datasets:read"], **claims))


def test_golden_machine_values_schema_and_scoped_list(dataset_client):
    client, root = dataset_client
    version, _, data = publish_fixture(root)
    response = read(client, f"/api/workbench/datasets/{version}")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["verification"] == "verified"
    assert body["dataset_ref"]["logical_hash"] == data["content_hash"]
    assert body["dataset_ref"]["logical_hash"] != body["dataset_ref"]["file_sha256"]
    assert body["schema"]["columns"][0]["logical_dtype"] == "string"
    assert body["schema"]["columns"][1]["logical_dtype"] == "decimal"
    assert body["profile"]["columns"][1]["missing_count"] == 1
    assert not body["capabilities"]["train"]
    assert body["eligibility"]["preprocessing_provenance"] == "verified_structural"
    # Match the JSON value, not a substring that can randomly appear inside a UUID/hash.
    assert '"001"' not in response.text and "=untrusted" not in response.text
    assert str(root) not in response.text and "rows" not in body
    path = "/api/workbench/datasets"
    assert read(client, path).json()["items"][0]["id"] == version
    assert read(client, path, tenant="org-b").json()["items"] == []
    assert read(client, path, actor="other", visibility="self").json()["items"] == []
    assert read(client, f"{path}/{version}", tenant="org-b").status_code == 404
    assert read(client, f"{path}/{version}", actor="other", visibility="self").status_code == 404
    assert client.request("GET", path, **signed("GET", path, scopes=["agent:read"])).status_code == 403


def test_pagination_query_signature_and_limits(dataset_client):
    client, root = dataset_client
    versions = [publish_fixture(root)[0] for _ in range(3)]
    path = "/api/workbench/datasets?limit=2"
    first = read(client, path).json()
    second = read(client, path + "&cursor=" + first["next_cursor"]).json()
    assert {x["id"] for x in first["items"] + second["items"]} == set(versions)
    assert len(first["items"]) == 2 and len(second["items"]) == 1
    request = signed("GET", path, scopes=["datasets:read"])
    assert client.request("GET", "/api/workbench/datasets?limit=1", **request).status_code == 401
    assert read(client, "/api/workbench/datasets?limit=51").status_code == 422
    assert read(client, "/api/workbench/datasets?run_id=invalid").status_code == 422


@pytest.mark.parametrize("legacy", [False, True])
def test_legacy_resolution_and_file_tampering(dataset_client, legacy):
    client, root = dataset_client
    version, path, _ = publish_fixture(root, legacy=legacy)
    url = f"/api/workbench/datasets/{version}"
    body = read(client, url).json()
    assert body["verification"] == "verified"
    assert body["compatibility"] == ("verified_legacy" if legacy else "native")
    content = path.read_bytes().replace(b"12.50", b"99.50")
    path.write_bytes(content)
    body = read(client, url).json()
    assert body["verification"] == "blocked"
    assert body["eligibility"]["reasons"] == ["file_hash_mismatch"]
    assert body["dataset_ref"] is None


def test_missing_output_no_path_guess_and_outside_root(dataset_client, tmp_path):
    client, root = dataset_client
    version, path, _ = publish_fixture(root, legacy=True)
    url = f"/api/workbench/datasets/{version}"
    with connection() as db:
        db.execute("UPDATE wb_outputs SET path=?", (str(tmp_path / "outside.json"),))
    assert read(client, url).json()["eligibility"]["reasons"] == ["artifact_unavailable_or_invalid"]
    with connection() as db:
        db.execute("DELETE FROM wb_outputs")
    assert path.exists()
    assert read(client, url).json()["eligibility"]["reasons"] == ["requires_migration"]


def test_v1_default_serialization_and_row_integrity():
    rows = [{"__wb_row_id": "0:2", "id": "001", "value": "12.50"}]
    expected = hashlib.sha256(json.dumps(rows, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    assert logical_hash(rows) == expected
    assert logical_hash(rows) != hashlib.sha256(json.dumps(rows, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    data = {"columns": ["id", "value"], "rows": rows, "numeric_columns": ["value"], "content_hash": expected}
    assert validate_machine(data, expected)["rows"][0]["id"] == "001"
    bad = {**data, "rows": rows * 2, "content_hash": logical_hash(rows * 2)}
    with pytest.raises(DatasetInvalid, match="invalid_source_row_id"):
        validate_machine(bad, bad["content_hash"])
    rows[0]["value"] = "Infinity"
    with pytest.raises(DatasetInvalid, match="non_finite"):
        validate_machine(data, expected)


@pytest.mark.parametrize("kind,expected", [("schema", "schema_hash_mismatch"),
                                          ("version", "logical_hash_mismatch"),
                                          ("provenance", "preprocessing_provenance_unknown")])
def test_schema_and_plan_drift_are_not_silently_accepted(dataset_client, kind, expected):
    client, root = dataset_client
    version, _, _ = publish_fixture(root)
    with connection() as db:
        row = db.execute("SELECT * FROM wb_dataset_versions WHERE id=?", (version,)).fetchone()
        manifest = json.loads(row["manifest"])
        if kind == "schema":
            manifest["schema"]["columns"][0]["logical_dtype"] = "decimal"
        elif kind == "version":
            manifest["content_hash"] = "0" * 64
        else:
            db.execute("UPDATE wb_data_plans SET confirmed_hash=NULL WHERE run_id=?", (row["run_id"],))
        db.execute("UPDATE wb_dataset_versions SET manifest=? WHERE id=?", (json.dumps(manifest), version))
    result = read(client, f"/api/workbench/datasets/{version}").json()
    assert expected in result["eligibility"]["reasons"]
    if kind != "provenance":
        assert result["dataset_ref"] is None
