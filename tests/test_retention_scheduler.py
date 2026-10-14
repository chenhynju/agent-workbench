"""Scheduler acceptance: real files and persistent policies, no training/Office use."""
import json
import os
import time
import uuid
from datetime import datetime, timezone

import pytest

from app.security import Principal
from app.store import connection
from app.workbench.data.datasets import snapshot_metadata, version_detail, visible_version
from app.workbench.data.governance import Dictionary, backfill_verified, publish_dictionary
from app.workbench.data.retention_supervisor import scan_once
from tests.test_dataset_versions import publish_fixture

pytest_plugins = ["tests.test_dataset_versions"]


def policy(root, principal, expires):
    identifier, path, _ = publish_fixture(root, tenant=principal.tenant)
    with connection(principal) as db:
        row = visible_version(db, identifier, principal)
        metadata = snapshot_metadata(db, row)
    detail = version_detail(row, metadata)
    with connection(principal) as db:
        backfill_verified(db, row, detail, principal)
        dictionary = Dictionary.model_validate({
            "columns": [{"name": c["name"], "logical_dtype": c["logical_dtype"], "privacy": "internal"}
                        for c in detail["schema"]["columns"]],
            "allowed_purposes": ["view"], "expires_at": expires,
        })
        publish_dictionary(db, identifier, principal, dictionary, 0)
    return identifier, path, row


def exercise_cooldown(root, principal):
    moment = time.time() + 1010
    stamp = datetime.fromtimestamp(moment, timezone.utc).isoformat()
    pinned = []
    for i in range(6):
        identifier, path, row = policy(root, principal, moment - 10 + i)
        pinned.append(path)
        with connection(principal) as db:
            db.execute("INSERT INTO events(run_id,stage,detail,created) VALUES(?,?,?,?)",
                       (row["run_id"], "dataset_cleanup", json.dumps({
                           "version_id": identifier, "status": "shared_outputs_retained"}), stamp))
    identifier, path, _ = policy(root, principal, moment - 1)
    result = scan_once(limit=1, now=moment, retry_seconds=60)
    assert [r["version_id"] for r in result] == [identifier]
    assert result[0]["status"] == "outputs_removed" and not path.exists()
    assert all(p.exists() for p in pinned)
    assert scan_once(limit=1, now=moment + 1) == []


def test_cooldown_rows_do_not_hide_later_expired_versions(dataset_client):
    _, root = dataset_client
    exercise_cooldown(root, Principal("org-a", "writer"))


def test_invalid_policy_is_audited_and_cooled_down(dataset_client):
    _, root = dataset_client
    principal = Principal("org-a", "writer")
    moment = time.time() + 1010
    identifier, path, _ = policy(root, principal, moment - 10)
    next_id, next_path, _ = policy(root, principal, moment - 1)
    with connection(principal) as db:
        db.execute("UPDATE wb_data_governance_revisions SET payload='{}' WHERE version_id=?", (identifier,))
    first = scan_once(limit=1, now=moment)
    assert first[0]["status"] == "retry_required" and path.exists()
    with connection(principal) as db:
        event = db.execute("SELECT detail FROM events WHERE stage='dataset_retention_attempt'").fetchone()
        assert json.loads(event["detail"])["version_id"] == identifier
        db.execute("UPDATE events SET created=? WHERE stage='dataset_retention_attempt'",
                   (datetime.fromtimestamp(moment, timezone.utc).isoformat(),))
    assert scan_once(limit=1, now=moment + 1)[0]["version_id"] == next_id
    assert not next_path.exists() and path.exists()
    assert scan_once(limit=1, now=moment + 2) == []
    assert scan_once(limit=1, now=moment + 61)[0]["version_id"] == identifier


@pytest.mark.skipif(not os.getenv("PG_TEST_API_URL"), reason="Isolated PostgreSQL required")
def test_postgres_scheduler_worker_role_and_fair_scan(monkeypatch, tmp_path):
    monkeypatch.setenv("AGENT_DATABASE_URL", os.environ["PG_TEST_WORKER_URL"])
    monkeypatch.setenv("WORKBENCH_DIR", str(tmp_path))
    with connection() as db:
        assert db.execute("SELECT current_database()").fetchone()[0].endswith("_test")
    exercise_cooldown(tmp_path, Principal(str(uuid.uuid4()), "writer"))
    exercise_retry_ready(tmp_path, Principal(str(uuid.uuid4()), "writer"))
    monkeypatch.setenv("AGENT_DATABASE_URL", os.environ["PG_TEST_API_URL"])
    with pytest.raises(ValueError, match="retention_worker_role_required"):
        scan_once()


def test_cli_rechecks_expiry_on_next_scheduled_tick(dataset_client):
    import queue
    import subprocess
    import sys
    import threading

    from app.security import report_digest

    _, root = dataset_client
    principal = Principal("org-a", "writer")
    identifier, path, _ = policy(root, principal, time.time() + 3600)
    environment = {key: value for key, value in os.environ.items()
                   if key.upper() in {"SYSTEMROOT", "WINDIR", "PATH", "TEMP", "TMP", "PYTHONPATH"}}
    environment.update(AGENT_DB=os.environ["AGENT_DB"], WORKBENCH_DIR=str(root), APP_ENV="development")
    process = subprocess.Popen(
        [sys.executable, "-m", "app.workbench.data.retention_supervisor", "--local-development", "--interval", "10"],
        env=environment, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    lines = queue.Queue()

    def collect():
        for line in process.stdout:
            lines.put(line)

    reader = threading.Thread(target=collect, daemon=True)
    reader.start()
    try:
        first = json.loads(lines.get(timeout=45))
        assert first == {"event": "retention_scan_completed", "processed": 0}
        assert path.exists()
        # Advance a synthetic policy into expiry, preserving its canonical hash.
        with connection(principal) as db:
            row = db.execute("SELECT payload FROM wb_data_governance_revisions WHERE version_id=?", (identifier,)).fetchone()
            payload = json.loads(row["payload"])
            payload["expires_at"] = time.time() - 1
            db.execute("UPDATE wb_data_governance_revisions SET payload=?,payload_hash=?,expires_at=? WHERE version_id=?",
                       (json.dumps(payload), report_digest(payload), payload["expires_at"], identifier))
        result = json.loads(lines.get(timeout=30))
        assert result["version_id"] == identifier and result["status"] == "outputs_removed"
        assert not path.exists()
        assert json.loads(lines.get(timeout=10)) == {"event": "retention_scan_completed", "processed": 1}
    finally:
        process.terminate()
        process.wait(timeout=15)
        reader.join(timeout=5)
        process.stdout.close()
    assert process.poll() is not None


def exercise_retry_ready(root, principal):
    moment = time.time() + 1010
    previous_id, previous_path, previous = policy(root, principal, moment - 10)
    fresh_id, fresh_path, _ = policy(root, principal, moment - 1)
    with connection(principal) as db:
        db.execute("INSERT INTO events(run_id,stage,detail,created) VALUES(?,?,?,?)",
                   (previous["run_id"], "dataset_retention_attempt", json.dumps({
                       "version_id": previous_id, "status": "retry_required"}),
                    datetime.fromtimestamp(moment - 61, timezone.utc).isoformat()))
    result = scan_once(limit=1, now=moment)
    assert result[0]["version_id"] == fresh_id and not fresh_path.exists()
    assert previous_path.exists()
    assert scan_once(limit=1, now=moment + 1)[0]["version_id"] == previous_id
    assert not previous_path.exists()


def test_retry_ready_rows_yield_to_unattempted_versions(dataset_client):
    _, root = dataset_client
    exercise_retry_ready(root, Principal("org-a", "writer"))
