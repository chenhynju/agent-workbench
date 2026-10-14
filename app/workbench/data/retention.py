"""Explicit expired-version retirement and retryable, registered-file cleanup.

No automatic startup purge. A supervisor calls retirement then cleanup separately.
Shared source assets and backups need their own retention policy and are not removed.
"""

import hashlib
import json
import time

from app.security import report_digest
from app.store import connection
from app.workbench.data.datasets import DatasetInvalid, visible_version
from app.workbench.data.governance import Dictionary
from app.workbench.storage import safe_path


def retirement_event(db, run_id, version_id):
    events = db.execute("SELECT detail FROM events WHERE run_id=? AND stage='dataset_retired' ORDER BY id",
                        (run_id,)).fetchall()
    for event in events:
        try:
            value = json.loads(event["detail"])
            if value.get("version_id") == version_id:
                return value
        except (ValueError, AttributeError):
            continue
    return None


def retire_expired(principal, version_id, governance_hash, now=None):
    """Fence access in a short transaction before any physical deletion."""
    with connection(principal) as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM wb_dataset_versions WHERE id=? AND tenant=? AND owner=?",
                         (version_id, principal.tenant, principal.actor)).fetchone()
        if not row:
            raise DatasetInvalid("retirement_owner_required")
        previous = retirement_event(db, row["run_id"], version_id)
        if previous:
            if previous["governance_hash"] != governance_hash:
                raise DatasetInvalid("retirement_request_conflict")
            return previous
        visible_version(db, version_id, principal)
        policy = db.execute("SELECT * FROM wb_data_governance_revisions WHERE version_id=? AND tenant=? "
                            "ORDER BY revision DESC LIMIT 1", (version_id, principal.tenant)).fetchone()
        if not policy or policy["payload_hash"] != governance_hash:
            raise DatasetInvalid("governance_changed")
        try:
            dictionary = Dictionary.model_validate_json(policy["payload"])
            if report_digest(json.loads(policy["payload"])) != policy["payload_hash"] or dictionary.expires_at != policy["expires_at"]:
                raise DatasetInvalid("governance_hash_mismatch")
        except ValueError:
            raise DatasetInvalid("governance_hash_mismatch") from None
        if dictionary.expires_at > (time.time() if now is None else now):
            raise DatasetInvalid("retention_not_expired")
        # Fence plans and request cancellation before deleting any registered output.
        db.execute("UPDATE wb_ml_plans SET status='data_unavailable',confirmed_hash=NULL "
                   "WHERE version_id=? AND tenant=?", (version_id, principal.tenant))
        from app.workbench.ml.jobs import request_cancel

        jobs = db.execute("SELECT j.id FROM wb_ml_jobs j JOIN wb_ml_plans p ON p.id=j.plan_id AND p.tenant=j.tenant "
                          "WHERE (p.version_id=? OR EXISTS(SELECT 1 FROM wb_ml_job_sources s WHERE s.job_id=j.id AND s.version_id=?)) AND j.tenant=? AND j.owner=? AND j.status IN ('queued','running','cancel_requested')",
                          (version_id, version_id, principal.tenant, principal.actor)).fetchall()
        for job in jobs:
            request_cancel(db, job["id"], principal, now=now)
        db.execute("UPDATE wb_ml_proposals SET status='data_unavailable',result=NULL,fencing=fencing+1,lease_owner=NULL,lease_until=NULL WHERE (version_id=? OR parent_job_id IN (SELECT job_id FROM wb_ml_job_sources WHERE version_id=?)) AND tenant=?",
                   (version_id, version_id, principal.tenant))
        event = {"version_id": version_id, "governance_hash": governance_hash,
                 "actor": principal.actor, "status": "retired", "cleanup_status": "pending"}
        db.execute("INSERT INTO events(run_id,stage,detail) VALUES(?,?,?)",
                   (row["run_id"], "dataset_retired", json.dumps(event)))
    return event


def cleanup_retired(principal, version_id):
    """Delete registered outputs only; preserve shared inputs and record external gaps.

Retirement is irreversible. Cleanup retries do not revive access. Never recurse or
accept client paths, and never delete a file whose bytes disagree with registration.
"""
    with connection(principal) as db:
        row = db.execute("SELECT * FROM wb_dataset_versions WHERE id=? AND tenant=? AND owner=?",
                         (version_id, principal.tenant, principal.actor)).fetchone()
        if not row or not retirement_event(db, row["run_id"], version_id):
            raise DatasetInvalid("retirement_required")
        # A source run can have multiple versions. Any retained sibling pins its outputs.
        siblings = db.execute("SELECT id FROM wb_dataset_versions WHERE run_id=? AND tenant=?",
                              (row["run_id"], principal.tenant)).fetchall()
        if any(not retirement_event(db, row["run_id"], sibling["id"]) for sibling in siblings):
            outputs = []
            pinned = True
        else:
            outputs = [dict(a) for a in db.execute("SELECT * FROM wb_outputs WHERE run_id=?",
                                                   (row["run_id"],)).fetchall()]
            pinned = False
        run_id = row["run_id"]
    deleted, missing, failed = [], [], []
    for artifact in outputs:
        try:
            path = safe_path(artifact["path"])
            if not path.exists():
                missing.append(artifact["id"])
                continue
            if artifact["size"] > 20_000_000 or path.stat().st_size != artifact["size"]:
                raise DatasetInvalid("artifact_size_mismatch")
            with path.open("rb") as stream:
                content = stream.read(20_000_001)
            if hashlib.sha256(content).hexdigest() != artifact["sha256"]:
                raise DatasetInvalid("file_hash_mismatch")
            path.unlink()
            deleted.append(artifact["id"])
        except (OSError, ValueError) as error:
            failed.append({"artifact_id": artifact["id"],
                           "code": error.code if isinstance(error, DatasetInvalid) else "cleanup_io_or_path_error"})
    from app.workbench.data.lifecycle import cleanup_lifecycle

    lifecycle = cleanup_lifecycle(principal, version_id)
    result = {"version_id": version_id, "status": "retry_required" if failed or lifecycle["pending"] else "shared_outputs_retained" if pinned else "outputs_removed",
              "deleted_artifact_ids": deleted, "already_missing_artifact_ids": missing, "failures": failed,
              "remaining": lifecycle["remaining"], "lifecycle": lifecycle, "policy_revision": lifecycle["policy_revision"]}
    with connection(principal) as db:
        db.execute("INSERT INTO events(run_id,stage,detail) VALUES(?,?,?)",
                   (run_id, "dataset_cleanup", json.dumps(result)))
    return result
