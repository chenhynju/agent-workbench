import json
import time
from decimal import Decimal

import pytest

from app.security import Principal
from app.store import connection
from app.workbench.data.datasets import DatasetInvalid, snapshot_metadata, version_detail, visible_version
from app.workbench.data.governance import (
    Dictionary,
    backfill_verified,
    parse_machine_values,
    publish_dictionary,
    require_purpose,
)
from app.workbench.ml.contracts import ExperimentPlan
from app.workbench.ml.repository import confirm_plan, create_plan, revise_plan
from tests.test_bridge import signed
from tests.test_dataset_versions import publish_fixture

pytest_plugins = ["tests.test_dataset_versions"]


def prepare(root, principal):
    identifier, path, data = publish_fixture(root, legacy=True)
    with connection(principal) as db:
        row = visible_version(db, identifier, principal)
        metadata = snapshot_metadata(db, row)
    detail = version_detail(row, metadata)
    with connection(principal) as db:
        saved = backfill_verified(db, row, detail, principal)
    dictionary = Dictionary.model_validate({"columns": [
        {"name": c["name"], "logical_dtype": c["logical_dtype"], "privacy": "internal"}
        for c in detail["schema"]["columns"]], "allowed_purposes": ["view", "train"],
        "expires_at": time.time() + 3600})
    return identifier, path, data, row, detail, saved, dictionary


def test_verified_legacy_backfill_is_idempotent_and_manifest_immutable(dataset_client):
    _, root = dataset_client
    principal = Principal("org-a", "writer")
    identifier, _, _, row, detail, saved, _ = prepare(root, principal)
    with connection(principal) as db:
        assert backfill_verified(db, row, detail, principal) == saved
        assert db.execute("SELECT manifest FROM wb_dataset_versions WHERE id=?", (identifier,)).fetchone()[0] == row["manifest"]
        assert len(db.execute("SELECT * FROM wb_dataset_schemas").fetchall()) == 1


def test_governance_revision_purpose_expiry_and_owner(dataset_client):
    _, root = dataset_client
    principal = Principal("org-a", "writer")
    identifier, _, _, _, _, _, dictionary = prepare(root, principal)
    with connection(principal) as db:
        db.execute("BEGIN IMMEDIATE")
        first = publish_dictionary(db, identifier, principal, dictionary, 0)
        assert require_purpose(db, identifier, principal, "train", first["governance_hash"])
        with pytest.raises(DatasetInvalid, match="usage_not_authorized"):
            require_purpose(db, identifier, principal, "export_raw")
        with pytest.raises(DatasetInvalid, match="retention_expired"):
            require_purpose(db, identifier, principal, "train", now=time.time() + 4000)
        with pytest.raises(DatasetInvalid, match="revision_conflict"):
            publish_dictionary(db, identifier, principal, dictionary, 0)
        dictionary.columns[1].unit = "CNY"
        second = publish_dictionary(db, identifier, principal, dictionary, 1)
        assert second["revision"] == 2
        with pytest.raises(DatasetInvalid, match="governance_changed"):
            require_purpose(db, identifier, principal, "train", first["governance_hash"])
        with pytest.raises(DatasetInvalid, match="owner_required"):
            publish_dictionary(db, identifier, Principal("org-a", "other"), dictionary, 2)


def test_machine_typed_copy_preserves_v1_source_ids_and_formula(dataset_client):
    _, root = dataset_client
    _, _, data, _, _, _, _ = prepare(root, Principal("org-a", "writer"))
    before = json.dumps(data, sort_keys=True)
    typed = parse_machine_values(data)
    assert typed[0]["id"] == "001" and typed[0]["value"] == Decimal("12.50")
    assert typed[0]["note"] == "=untrusted" and typed[1]["value"] is None
    assert json.dumps(data, sort_keys=True) == before
    data["numeric_columns"] = ["value"]
    data["rows"][0]["value"] = "1e10000"
    with pytest.raises(DatasetInvalid, match="invalid_typed"):
        parse_machine_values(data)


def test_published_purposes_gate_version_source_result_and_artifact(dataset_client, monkeypatch):
    """API regression for production accepting policy writes but ignoring reads."""
    client, root = dataset_client
    principal = Principal('org-a', 'writer')
    identifier, _, _, row, _, _, dictionary = prepare(root, principal)
    from app.api import app
    from app.security import auth
    monkeypatch.setenv('AGENT_AUTH_MODE', 'token')
    monkeypatch.setenv('AGENT_TOKEN', 'purpose-api-test-token-long-enough')
    app.dependency_overrides[auth] = lambda: principal
    try:
        dictionary.allowed_purposes = ['view']
        with connection(principal) as db:
            publish_dictionary(db, identifier, principal, dictionary, 0)
            artifact = db.execute('SELECT id FROM wb_outputs WHERE run_id=?', (row['run_id'],)).fetchone()['id']
        assert client.get(f'/api/workbench/datasets/{identifier}').json()['verification'] == 'verified'
        assert client.get(f'/api/workbench/artifacts/{artifact}').status_code == 403
        dictionary.allowed_purposes = ['export_raw']
        with connection(principal) as db:
            publish_dictionary(db, identifier, principal, dictionary, 1)
        blocked = client.get(f'/api/workbench/datasets/{identifier}').json()
        assert blocked['verification'] == 'blocked' and blocked['schema'] is None and blocked['profile'] is None
        assert blocked['eligibility']['reasons'] == ['usage_not_authorized']
        assert client.get(f"/api/workbench/tasks/{row['run_id']}").status_code == 403
        dictionary.allowed_purposes = ['view', 'export_raw']
        with connection(principal) as db:
            publish_dictionary(db, identifier, principal, dictionary, 2)
        assert client.get(f'/api/workbench/artifacts/{artifact}').status_code == 200
    finally:
        app.dependency_overrides.pop(auth, None)


def test_plan_persistence_idempotency_revision_and_governance_invalidation(dataset_client):
    _, root = dataset_client
    principal = Principal("org-a", "writer")
    identifier, _, _, _, detail, _, dictionary = prepare(root, principal)
    dictionary.columns[0].role = "feature"
    dictionary.columns[0].available_at = "before_prediction"
    dictionary.columns[1].role = "target"
    dictionary.columns[1].unit = "CNY"
    dictionary.columns[1].label_definition = "measured amount"
    with connection(principal) as db:
        db.execute("BEGIN IMMEDIATE")
        governance = publish_dictionary(db, identifier, principal, dictionary, 0)
        plan = ExperimentPlan.model_validate({
            "dataset_ref": {**detail["dataset_ref"], "governance_hash": governance["governance_hash"]},
            "goal": "estimate amount", "task": "regression", "target": "value", "target_unit": "CNY",
            "label_definition": "measured amount", "sample_unit": "one row", "prediction_time": "before value",
            "features": [{"name": "id", "kind": "categorical", "available_at": "before_prediction", "privacy": "internal"}],
            "split": {"strategy": "random"}, "candidates": [{"algorithm": "linear"}], "primary_metric": "mae",
        })
        saved = create_plan(db, plan, principal, "request-1")
        assert create_plan(db, plan, principal, "request-1")["id"] == saved["id"]
        confirmed = confirm_plan(db, saved["id"], principal, 1, plan.digest())
        assert confirmed["status"] == "confirmed"
        plan.goal = "revised estimate"
        with pytest.raises(DatasetInvalid, match="idempotency"):
            create_plan(db, plan, principal, "request-1")
        revised = revise_plan(db, saved["id"], principal, plan, 1)
        assert revised["revision"] == 2 and revised["confirmed_hash"] is None
        assert len(db.execute("SELECT * FROM wb_ml_plan_revisions").fetchall()) == 2
        with pytest.raises(DatasetInvalid, match="confirmation_conflict"):
            confirm_plan(db, saved["id"], principal, 1, saved["plan_hash"])
        with pytest.raises(DatasetInvalid, match="expired"):
            confirm_plan(db, saved["id"], principal, 2, plan.digest(), now=time.time() + 90000)
        dictionary.columns[0].unit = "changed"
        publish_dictionary(db, identifier, principal, dictionary, 1)
        with pytest.raises(DatasetInvalid, match="governance_changed"):
            confirm_plan(db, saved["id"], principal, 2, plan.digest())


def test_signed_governance_routes_reject_read_scope_cross_org_and_stale_revision(dataset_client):
    client, root = dataset_client
    identifier, _, _, _, _, _, dictionary = prepare(root, Principal("org-a", "writer"))
    url = f"/api/workbench/datasets/{identifier}/governance"
    body = {"expected_revision": 0, "dictionary": dictionary.model_dump(mode="json")}
    assert client.request("POST", url, **signed("POST", url, body, scopes=["datasets:read"])).status_code == 403
    assert client.request("POST", url, **signed("POST", url, body, scopes=["datasets:manage"], tenant="org-b")).status_code == 404
    assert client.request("POST", url, **signed("POST", url, body, scopes=["datasets:manage"], actor="other")).status_code == 403
    request = signed("POST", url, body, scopes=["datasets:manage"])
    saved = client.request("POST", url, **request)
    assert saved.status_code == 200, saved.text
    assert client.request("POST", url, **request).status_code == 401
    assert client.request("POST", url, **signed("POST", url, body, scopes=["datasets:manage"])).status_code == 409
    result = client.request("GET", url, **signed("GET", url, scopes=["datasets:read"])).json()
    assert result["revision"] == 1 and result["schema"] and result["status"] == "configured"
    assert client.request("GET", url, **signed("GET", url, scopes=["datasets:read"], tenant="org-b")).status_code == 404


def test_persisted_schema_and_governance_payload_tampering_rejected(dataset_client):
    _, root = dataset_client
    principal = Principal("org-a", "writer")
    identifier, _, _, row, detail, _, dictionary = prepare(root, principal)
    with connection(principal) as db:
        db.execute("BEGIN IMMEDIATE")
        publish_dictionary(db, identifier, principal, dictionary, 0)
        db.execute("UPDATE wb_dataset_schemas SET payload='{}' WHERE version_id=?", (identifier,))
        with pytest.raises(DatasetInvalid, match="persisted_schema_mismatch"):
            backfill_verified(db, row, detail, principal)
        db.execute("UPDATE wb_data_governance_revisions SET payload='{}' WHERE version_id=?", (identifier,))
        with pytest.raises(DatasetInvalid, match="governance_hash_mismatch"):
            require_purpose(db, identifier, principal, "train")


def test_expired_governance_blocks_profile_and_download_before_file_read(dataset_client, monkeypatch):
    client, root = dataset_client
    principal = Principal("org-a", "writer")
    identifier, _, _, _, _, _, dictionary = prepare(root, principal)
    dictionary.allowed_purposes = ["view", "export_raw"]
    with connection(principal) as db:
        publish_dictionary(db, identifier, principal, dictionary, 0)
        artifact = db.execute("SELECT id FROM wb_outputs LIMIT 1").fetchone()["id"]
    monkeypatch.setattr("app.workbench.data.datasets.time.time", lambda: dictionary.expires_at + 1)
    monkeypatch.setattr("app.workbench.data.governance.time.time", lambda: dictionary.expires_at + 1)
    # Token mode avoids changing the bridge authentication clock during expiry simulation.
    monkeypatch.setenv("AGENT_AUTH_MODE", "token")
    monkeypatch.setenv("AGENT_TOKEN", "expiry-test-token-with-sufficient-length")
    monkeypatch.setenv("AGENT_TENANT", "org-a")
    from app.api import app
    from app.security import auth

    app.dependency_overrides[auth] = lambda: principal
    try:
        monkeypatch.setattr("app.workbench.data.datasets._read_artifact",
                            lambda _: pytest.fail("Expired source must not be opened"))
        response = client.get(f"/api/workbench/datasets/{identifier}")
        assert response.status_code == 200
        assert response.json()["eligibility"]["reasons"] == ["retention_expired"]
        assert response.json()["profile"] is None
        assert response.json()["retention_policy"]["status"] == "expired"
        assert client.get(f"/api/workbench/artifacts/{artifact}").status_code == 403
    finally:
        app.dependency_overrides.pop(auth, None)
