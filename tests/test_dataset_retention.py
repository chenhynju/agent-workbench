import hashlib
import json
import time

import pytest

from app.security import Principal
from app.store import connection
from app.workbench.data.datasets import DatasetInvalid, visible_version
from app.workbench.data.governance import publish_dictionary
from app.workbench.data.retention import cleanup_retired, retire_expired
from tests.test_dataset_governance import prepare

pytest_plugins = ["tests.test_dataset_versions"]


def test_supervisor_latest_policy_terminal_idempotence_and_shared_inputs(dataset_client):
    from app.workbench.data.retention_supervisor import scan_once

    _, root = dataset_client
    principal = Principal("org-a", "writer")
    identifier, path, _, _, _, _, dictionary = prepare(root, principal)
    with connection(principal) as db:
        publish_dictionary(db, identifier, principal, dictionary, 0)
    assert scan_once(now=dictionary.expires_at - 1) == []
    result = scan_once(now=dictionary.expires_at + 1)
    assert result[0]["version_id"] == identifier and result[0]["status"] == "outputs_removed"
    assert not path.exists() and result[0]["remaining"]
    assert scan_once(now=dictionary.expires_at + 2) == []


def expired(root):
    principal = Principal("org-a", "writer")
    identifier, path, _, row, _, _, dictionary = prepare(root, principal)
    with connection(principal) as db:
        policy = publish_dictionary(db, identifier, principal, dictionary, 0)
    event = retire_expired(principal, identifier, policy["governance_hash"], now=dictionary.expires_at + 1)
    return principal, identifier, path, row, policy, event


def test_retirement_idempotent_and_cleanup_retryable(dataset_client):
    _, root = dataset_client
    principal, identifier, path, row, policy, event = expired(root)
    assert retire_expired(principal, identifier, policy["governance_hash"]) == event
    with connection(principal) as db:
        from fastapi import HTTPException

        with pytest.raises(HTTPException) as caught:
            visible_version(db, identifier, principal)
        assert caught.value.status_code == 410
    result = cleanup_retired(principal, identifier)
    assert result["status"] == "outputs_removed" and not path.exists()
    assert result["remaining"]  # Do not pretend shared raw inputs/backups were deleted.
    assert cleanup_retired(principal, identifier)["already_missing_artifact_ids"]
    with connection(principal) as db:
        assert len(db.execute("SELECT * FROM events WHERE run_id=? AND stage='dataset_retired'", (row["run_id"],)).fetchall()) == 1


def test_retirement_invalidates_plans_and_blocks_task_result(dataset_client):
    client, root = dataset_client
    principal = Principal("org-a", "writer")
    identifier, _, _, row, _, _, dictionary = prepare(root, principal)
    with connection(principal) as db:
        policy = publish_dictionary(db, identifier, principal, dictionary, 0)
        db.execute("INSERT INTO wb_ml_plans(id,version_id,tenant,owner,revision,payload,plan_hash,status,confirmed_hash,expires_at,request_key,request_hash) "
                   "VALUES(?,?,?,?,1,'{}','hash','confirmed','hash',?,?,'request')",
                   ("plan-to-invalidate", identifier, principal.tenant, principal.actor, dictionary.expires_at, "unique-key"))
    retire_expired(principal, identifier, policy["governance_hash"], now=dictionary.expires_at + 1)
    with connection(principal) as db:
        plan = db.execute("SELECT * FROM wb_ml_plans WHERE id='plan-to-invalidate'").fetchone()
        assert plan["status"] == "data_unavailable" and plan["confirmed_hash"] is None
    from tests.test_bridge import signed

    url = f"/api/workbench/tasks/{row['run_id']}"
    assert client.request("GET", url, **signed("GET", url, scopes=["agent:read"])).status_code == 403


def test_cleanup_hash_tampering_preserves_file(dataset_client):
    _, root = dataset_client
    principal, identifier, path, _, _, _ = expired(root)
    path.write_bytes(path.read_bytes().replace(b"12.50", b"99.50"))
    result = cleanup_retired(principal, identifier)
    assert result["status"] == "retry_required" and path.exists()
    assert result["failures"][0]["code"] == "file_hash_mismatch"


def test_unexpired_wrong_owner_and_retained_sibling(dataset_client):
    _, root = dataset_client
    principal = Principal("org-a", "writer")
    identifier, path, _, row, _, _, dictionary = prepare(root, principal)
    with connection(principal) as db:
        policy = publish_dictionary(db, identifier, principal, dictionary, 0)
    with pytest.raises(DatasetInvalid, match="not_expired"):
        retire_expired(principal, identifier, policy["governance_hash"], now=time.time())
    with pytest.raises(DatasetInvalid, match="owner_required"):
        retire_expired(Principal("org-a", "other"), identifier, policy["governance_hash"])
    with connection(principal) as db:
        db.execute("INSERT INTO wb_dataset_versions(id,run_id,tenant,owner,content_hash,manifest) VALUES(?,?,?,?,?,?)",
                   ("retained-sibling", row["run_id"], principal.tenant, principal.actor,
                    hashlib.sha256(b"sibling").hexdigest(), json.dumps({})))
    retire_expired(principal, identifier, policy["governance_hash"], now=dictionary.expires_at + 1)
    assert cleanup_retired(principal, identifier)["status"] == "shared_outputs_retained"
    assert path.exists()
