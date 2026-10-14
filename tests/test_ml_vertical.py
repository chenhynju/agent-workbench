"""Opt-in real API/control-worker/isolated CPU execution; never fits on host."""
import hashlib
import io
import json
import os
import time
import uuid
import zipfile
from pathlib import Path

import pytest

from app.security import Principal, report_digest
from app.store import connection
from app.workbench.data.datasets import machine_schema, snapshot_metadata, version_detail, visible_version
from app.workbench.data.engine import execute
from app.workbench.data.governance import Dictionary, backfill_verified, publish_dictionary
from app.workbench.ml.provenance import capture, unchanged
from app.workbench.ml.runtime import LocalPool
from app.workbench.ml.worker import tick
from tests.test_bridge import signed

pytest_plugins = ["tests.test_dataset_versions"]


def cleaned_fixture(root, shift=0):
    root.mkdir(parents=True, exist_ok=True)
    run, asset, version, output = [str(uuid.uuid4()) for _ in range(4)]
    source = root / "regression-original.csv"
    source.write_text("x,category,y\n" + "".join(f"{i/10+shift:.1f},{'AB'[i%2]},{3*(i/10+shift) + (i%2)*2 + (i%7-3)*.01:.2f}\n" for i in range(600)), encoding="utf-8")
    cleaning = {"title": "合成回归原件清洗", "sources": [{"index": 0}], "operations": [
        {"op": "cast", "column": c, "dtype": "decimal"} for c in ("x", "y")], "chart": "none"}
    code_snapshot = capture()
    result = execute([source], cleaning)
    code_hashes = unchanged(code_snapshot)
    data = {k: result[k] for k in ("columns", "numeric_columns", "date_columns", "rows", "content_hash")}
    target = root / "dataset.json"
    encoded = json.dumps(data, ensure_ascii=False, indent=2).encode()
    target.write_bytes(encoded)
    raw_sha = hashlib.sha256(source.read_bytes()).hexdigest()
    file_sha = hashlib.sha256(encoded).hexdigest()
    plan_hash = report_digest(cleaning)
    schema = machine_schema(data)
    manifest = {"artifact": "dataset.json", "content_hash": data["content_hash"], "row_count": 600,
                "input_assets": [{"id": asset, "sha256": raw_sha}], "plan_hash": plan_hash,
                "machine_artifact_id": output, "file_sha256": file_sha, "schema": schema, "schema_hash": report_digest(schema), "executed_source": code_snapshot, "executed_source_hashes": code_hashes}
    principal = Principal("org-a", "writer")
    with connection(principal) as db:
        db.execute("INSERT INTO runs(id,tenant,request_key,input,requester,status,workflow_version) VALUES(?,?,?,?,?,'completed',4)", (run, principal.tenant, run, "{}", principal.actor))
        db.execute("INSERT INTO wb_assets(id,tenant,owner,name,path,sha256,size,profile) VALUES(?,?,?,?,?,?,?,?)", (asset, principal.tenant, principal.actor, source.name, str(source), raw_sha, source.stat().st_size, "{}"))
        db.execute("INSERT INTO wb_outputs(id,run_id,name,path,mime,sha256,size,validation) VALUES(?,?,?,?,?,?,?,?)", (output, run, target.name, str(target), "application/json", file_sha, len(encoded), "{}"))
        db.execute("INSERT INTO wb_data_plans(run_id,tenant,owner,payload,payload_hash,confirmed_hash,status,expires) VALUES(?,?,?,?,?,?,'completed',0)", (run, principal.tenant, principal.actor, json.dumps(cleaning), plan_hash, plan_hash))
        db.execute("INSERT INTO wb_dataset_versions(id,run_id,tenant,owner,content_hash,manifest) VALUES(?,?,?,?,?,?)", (version, run, principal.tenant, principal.actor, data["content_hash"], json.dumps(manifest)))
        row = visible_version(db, version, principal)
        detail = version_detail(row, snapshot_metadata(db, row))
        assert detail["verification"] == "verified", detail
        backfill_verified(db, row, detail, principal)
        dictionary = Dictionary.model_validate({"columns": [
            {"name": "x", "logical_dtype": "decimal", "role": "feature", "privacy": "internal", "available_at": "before_prediction", "unit": "unit"},
            {"name": "category", "logical_dtype": "string", "role": "feature", "privacy": "internal", "available_at": "before_prediction"},
            {"name": "y", "logical_dtype": "decimal", "role": "target", "privacy": "internal", "unit": "CNY", "label_definition": "synthetic measured outcome"}],
            "allowed_purposes": ["view", "train", "predict", "export_raw", "export_model", "llm_profile"], "expires_at": time.time()+3600})
        governance = publish_dictionary(db, version, principal, dictionary, 0)
    plan = {"dataset_ref": {**detail["dataset_ref"], "governance_hash": governance["governance_hash"]},
            "goal": "estimate synthetic amount", "task": "regression", "target": "y", "target_unit": "CNY", "label_definition": "synthetic measured outcome",
            "sample_unit": "one independent synthetic event", "prediction_time": "before y observed",
            "features": [{"name": "x", "kind": "numeric", "unit": "unit", "available_at": "before_prediction", "privacy": "internal"}, {"name": "category", "kind": "categorical", "available_at": "before_prediction", "privacy": "internal"}],
            "split": {"strategy": "random"}, "candidates": [{"algorithm": a} for a in ("linear", "tree", "forest")], "primary_metric": "mae",
            "budget": {"fits": 4, "wall_seconds": 120, "memory_mb": 512, "encoded_features": 1000}}
    return version, plan


def request(client, method, path, body=None, key="vertical-request-001", **claims):
    packet = signed(method, path, body, scopes=["experiments:read", "experiments:plan", "experiments:train", "experiments:manage"], **claims)
    packet["headers"]["Idempotency-Key"] = key
    response = client.request(method, path, **packet)
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.skipif(os.getenv("ML_REAL_VERTICAL") != "1", reason="requires qualified disposable local pool")
def test_actual_cleaning_api_queue_training_independent_test_settlement(dataset_client):
    client, root = dataset_client
    version, plan = cleaned_fixture(root)
    pool = LocalPool.from_environment()
    saved = request(client, "POST", "/api/workbench/experiments/plans", {"plan": plan})
    saved = request(client, "POST", f"/api/workbench/experiments/plans/{saved['id']}/confirm", {"expected_revision": 1, "plan_hash": saved["plan_hash"]})
    job = request(client, "POST", "/api/workbench/experiments/jobs", {"plan_id": saved["id"], "plan_hash": saved["plan_hash"]}, key="vertical-train-001")
    assert tick(pool, "vertical-worker")
    trained = request(client, "GET", f"/api/workbench/experiments/jobs/{job['id']}")
    assert trained["status"] == "completed", trained
    assert trained["result"]["fits"] == 4 and "frozen" not in trained["result"]
    assert 0 < trained["charged_seconds"] <= 120
    finalized = request(client, "POST", f"/api/workbench/experiments/jobs/{job['id']}/finalize", {"freeze_hash": trained["result"]["freeze_hash"]}, key="vertical-test-001")
    assert request(client, "POST", f"/api/workbench/experiments/jobs/{job['id']}/finalize", {"freeze_hash": trained["result"]["freeze_hash"]}, key="different-key-001")["id"] == finalized["id"]
    assert tick(pool, "vertical-worker")
    evaluated = request(client, "GET", f"/api/workbench/experiments/jobs/{finalized['id']}")
    assert evaluated["status"] == "completed", evaluated
    assert evaluated["result"]["test"]["sample_count"] == 120
    assert evaluated["result"]["test"]["mae"] < trained["result"]["validation"]["dummy"]["mae"] * .1
    next_version, next_plan = cleaned_fixture(root / "new-version", shift=5)
    assert next_plan["dataset_ref"]["logical_hash"] != plan["dataset_ref"]["logical_hash"]
    prediction = request(client, "POST", f"/api/workbench/experiments/jobs/{job['id']}/predict", {"version_id": next_version, "freeze_hash": trained["result"]["freeze_hash"]}, key="vertical-predict-001")
    assert tick(pool, "vertical-worker")
    predicted = request(client, "GET", f"/api/workbench/experiments/jobs/{prediction['id']}")
    assert predicted["status"] == "completed", predicted
    assert len(predicted["result"]["predictions"]) == 600
    assert predicted["result"]["prediction_ref"]["version_id"] == next_version
    archived = request(client, "POST", f"/api/workbench/experiments/jobs/{job['id']}/archive", {"mode": "complete"}, key="vertical-archive-001")
    assert tick(pool, "vertical-worker")
    archive_job = request(client, "GET", f"/api/workbench/experiments/jobs/{archived['id']}")
    assert archive_job["status"] == "completed", archive_job
    download_path = f"/api/workbench/experiments/jobs/{archived['id']}/archive"
    response = client.request("GET", download_path, **signed("GET", download_path, scopes=["experiments:read"]))
    assert response.status_code == 200, response.text
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        assert manifest["mode"] == "complete" and not manifest["missing_inputs"]
        assert any(name.startswith("prediction-inputs/") for name in manifest["members"])
        for name, checksum in manifest["members"].items():
            assert hashlib.sha256(archive.read(name)).hexdigest() == checksum
    reference = request(client, "POST", f"/api/workbench/experiments/jobs/{job['id']}/archive", {"mode": "reference"}, key="vertical-reference-001")
    assert tick(pool, "vertical-worker")
    reference_job = request(client, "GET", f"/api/workbench/experiments/jobs/{reference['id']}")
    assert reference_job["status"] == "completed" and reference_job["result"]["archive"]["missing_inputs"]
    replay = request(client, "POST", f"/api/workbench/experiments/jobs/{archived['id']}/replay", key="vertical-replay-001")
    assert tick(pool, "vertical-worker")
    reproduced = request(client, "GET", f"/api/workbench/experiments/jobs/{replay['id']}")
    assert reproduced["status"] == "completed", reproduced
    assert reproduced["result"]["replay"]["status"] == "reproduced_from_originals"
    assert reproduced["result"]["replay"]["prediction_checks"][0]["status"] == "matched"
    with connection() as db:
        ledgers = [dict(r) for r in db.execute("SELECT * FROM wb_ml_cpu_ledger").fetchall()]
        assert len(ledgers) == 6 and all(r["status"] == "settled" for r in ledgers)
    evidence = {"synthetic": True, "dataset_version": version, "training": trained, "test": evaluated, "prediction": predicted, "archive": archive_job, "reference": reference_job, "replay": reproduced, "ledger": ledgers}
    Path(".test-runs/ml-real-vertical.json").write_text(json.dumps(evidence, indent=2, ensure_ascii=False), encoding="utf-8")
