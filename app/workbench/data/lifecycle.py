"""Owner-approved source disposal and registered derived-copy lifecycle.

Only the worker deletes bytes. API policy requests never accept paths. Unregistered
external backups remain an explicit gap; this module never searches disk for data.
"""
import hashlib
import json
import os
import uuid
from pathlib import Path
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.security import report_digest
from app.store import connection
from app.workbench.data.datasets import DatasetInvalid
from app.workbench.storage import safe_path


class RetentionPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    remove_originals: bool = False
    backup_scope: Literal["external_pending", "registered_local_only"] = "external_pending"


class PolicyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    expected_revision: int = Field(ge=0)
    policy: RetentionPolicy


def version_row(db, version_id, principal, write=False):
    row = db.execute("SELECT * FROM wb_dataset_versions WHERE id=? AND tenant=?", (version_id, principal.tenant)).fetchone()
    if not row or ((write or principal.visibility == "self") and row["owner"] != principal.actor):
        raise HTTPException(404, "dataset_not_visible")
    return dict(row)


def latest_policy(db, version_id):
    if os.getenv("AGENT_DATABASE_URL") and not db.execute("SELECT to_regclass('agent_data.wb_retention_schema_meta') AS name").fetchone()["name"]:
        raise HTTPException(503, "retention_migration_required")
    if db.execute("SELECT version FROM wb_retention_schema_meta WHERE id=1").fetchone()[0] != 1:
        raise HTTPException(503, "retention_migration_required")
    row = db.execute("SELECT * FROM wb_retention_policies WHERE version_id=? ORDER BY revision DESC LIMIT 1", (version_id,)).fetchone()
    if not row:
        return 0, RetentionPolicy()
    if report_digest(json.loads(row["payload"])) != row["payload_hash"]:
        raise DatasetInvalid("retention_policy_hash_mismatch")
    return row["revision"], RetentionPolicy.model_validate_json(row["payload"])


def publish_policy(db, version_id, principal, request):
    row = version_row(db, version_id, principal, write=True)
    revision, _ = latest_policy(db, version_id)
    if request.expected_revision != revision:
        raise DatasetInvalid("retention_policy_revision_conflict")
    if not request.policy.remove_originals:
        for source in json.loads(row["manifest"]).get("input_assets", []):
            if db.execute("SELECT asset_id FROM wb_asset_disposals WHERE asset_id=?", (source["id"],)).fetchone():
                raise DatasetInvalid("original_disposal_irreversible")
    if request.policy.remove_originals:
        for source in json.loads(row["manifest"]).get("input_assets", []):
            asset = db.execute("SELECT owner,sha256 FROM wb_assets WHERE id=? AND tenant=?", (source["id"], principal.tenant)).fetchone()
            disposed = db.execute("SELECT asset_id FROM wb_asset_disposals WHERE asset_id=? AND tenant=? AND owner=?",
                                  (source["id"], principal.tenant, principal.actor)).fetchone()
            if not disposed and (not asset or asset["owner"] != principal.actor or asset["sha256"] != source["sha256"]):
                raise DatasetInvalid("original_asset_owner_or_hash_required")
    payload = request.policy.model_dump(mode="json")
    db.execute("INSERT INTO wb_retention_policies(id,version_id,tenant,owner,revision,payload,payload_hash) VALUES(?,?,?,?,?,?,?)",
               (str(uuid.uuid4()), version_id, principal.tenant, principal.actor, revision + 1, json.dumps(payload), report_digest(payload)))
    return {"revision": revision + 1, "policy": payload}


def worker_only(db):
    if os.getenv("AGENT_DATABASE_URL"):
        role = db.execute("SELECT current_user AS name,rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user").fetchone()
        if role["name"] != "agent_worker" or role["rolsuper"] or role["rolbypassrls"]:
            raise DatasetInvalid("retention_worker_role_required")


def registered_bytes(value, expected_hash=None):
    path = safe_path(value)
    # Reject aliases rather than unlinking a resolved symlink target.
    original = Path(value).absolute()
    if any(p.is_symlink() for p in [original, *original.parents]):
        raise DatasetInvalid("retention_symlink_rejected")
    if not path.is_file() or not 0 <= path.stat().st_size <= 20_000_000:
        raise DatasetInvalid("retention_file_size_invalid")
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if len(data) > 20_000_000 or (expected_hash and digest != expected_hash):
        raise DatasetInvalid("retention_file_hash_mismatch")
    return path, digest, len(data)


def register_file(db, version_id, principal, value, kind, job_id=None, expected_hash=None):
    """Trusted worker call, never an HTTP path upload or external model import."""
    worker_only(db)
    version_row(db, version_id, principal, write=True)
    if kind not in {"ml_input", "ml_output", "ml_log", "backup", "archive", "prediction", "report"}:
        raise DatasetInvalid("retention_file_kind_invalid")
    if job_id:
        job = db.execute("SELECT j.id FROM wb_ml_jobs j JOIN wb_ml_plans p ON p.id=j.plan_id "
                         "WHERE j.id=? AND p.version_id=? AND j.tenant=? AND j.owner=?",
                         (job_id, version_id, principal.tenant, principal.actor)).fetchone()
        if not job:
            raise DatasetInvalid("retention_job_parent_mismatch")
    path, digest, size = registered_bytes(value, expected_hash)
    if db.execute("SELECT id FROM wb_assets WHERE path=?", (str(path),)).fetchone() or db.execute(
        "SELECT id FROM wb_outputs WHERE path=?", (str(path),)
    ).fetchone():
        raise DatasetInvalid("retention_file_aliases_source_or_output")
    old = db.execute("SELECT * FROM wb_retention_files WHERE version_id=? AND path=?", (version_id, str(path))).fetchone()
    if old:
        if old["sha256"] != digest or old["size"] != size or old["kind"] != kind or old["job_id"] != job_id or old["status"] != "registered":
            raise DatasetInvalid("retention_file_registration_conflict")
        return old["id"]
    identifier = str(uuid.uuid4())
    db.execute("INSERT INTO wb_retention_files(id,version_id,tenant,owner,job_id,kind,path,sha256,size) VALUES(?,?,?,?,?,?,?,?,?)",
               (identifier, version_id, principal.tenant, principal.actor, job_id, kind, str(path), digest, size))
    return identifier


def register_job_files(job):
    """Called by the controller only after its container is proved reclaimed."""
    from app.security import Principal

    principal = Principal(job["tenant"], job["owner"])
    with connection(principal) as db:
        worker_only(db)
        version_id = db.execute("SELECT version_id FROM wb_ml_plans WHERE id=?", (job["plan_id"],)).fetchone()["version_id"]
    path = safe_path(job["input_ref"])
    candidates = [(path, "ml_input", job["input_hash"]),
                  (path.parent / (job["id"] + ".output.json"), "ml_output", None),
                  (path.parent / (job["id"] + ".stderr.txt"), "ml_log", None),
                  (path.parent / (job["id"] + ".zip"), "archive", None)]
    candidates.extend((path.parent / (job["id"] + "-replay-" + phase + ".json"), "ml_input", None) for phase in ("clean", "train", "test", "explore"))
    candidates.extend((path.parent / (job["id"] + "-replay-" + phase + "-" + str(index) + ".json"), "ml_input", None) for index in range(3) for phase in ("prediction", "prediction-clean"))
    for candidate, kind, digest in candidates:
        if candidate.exists():
            with connection(principal) as db:
                register_file(db, version_id, principal, str(candidate), kind, job["id"], digest)


def delete_registered(artifact):
    path = safe_path(artifact["path"])
    if not path.exists():
        return "already_missing"
    checked, _, size = registered_bytes(artifact["path"], artifact["sha256"])
    if size != artifact["size"]:
        raise DatasetInvalid("retention_file_size_mismatch")
    checked.unlink()
    return "deleted"


def source_pinned(db, asset_id):
    from app.workbench.data.retention import retirement_event

    # The worker sees ALL references, including other owners and ungoverned Office.
    runs = db.execute("SELECT id,input,status FROM runs WHERE workflow_version IN (3,4) LIMIT 10001").fetchall()
    if len(runs) > 10000:
        return True
    for run in runs:
        try:
            references = json.loads(run["input"]).get("assets", [])
            if not isinstance(references, list):
                return True
        except (ValueError, AttributeError):
            return True
        versions = db.execute("SELECT id,manifest FROM wb_dataset_versions WHERE run_id=?", (run["id"],)).fetchall()
        manifest_refs = []
        for version in versions:
            manifest_refs.extend(s["id"] for s in json.loads(version["manifest"]).get("input_assets", []))
        if asset_id not in references and asset_id not in manifest_refs:
            continue
        if run["status"] not in {"completed", "failed", "cancelled", "rejected"} or not versions:
            return True
        if any(not retirement_event(db, run["id"], v["id"]) or not latest_policy(db, v["id"])[1].remove_originals for v in versions):
            return True
    return False


def cleanup_lifecycle(principal, version_id):
    from app.workbench.data.retention import retirement_event

    failures, remaining, removed = [], [], []
    with connection(principal) as db:
        worker_only(db)
        row = version_row(db, version_id, principal, write=True)
        if not retirement_event(db, row["run_id"], version_id):
            raise DatasetInvalid("retirement_required")
        revision, policy = latest_policy(db, version_id)
        jobs = [dict(j) for j in db.execute("SELECT j.* FROM wb_ml_jobs j JOIN wb_ml_plans p ON p.id=j.plan_id WHERE p.version_id=? OR EXISTS(SELECT 1 FROM wb_ml_job_sources s WHERE s.job_id=j.id AND s.version_id=?)",
                                           (version_id, version_id)).fetchall()]
        if any(j["status"] in {"queued", "running", "cancel_requested"} or j["container_id"] for j in jobs):
            return {"policy_revision": revision, "pending": True, "remaining": ["ml_runtime_reclamation_pending"], "failures": [], "removed": []}
        # No live writer remains; erase serialized weights/predictions in the DB.
        db.execute("UPDATE wb_ml_jobs SET result=NULL WHERE plan_id IN (SELECT id FROM wb_ml_plans WHERE version_id=?) OR id IN (SELECT job_id FROM wb_ml_job_sources WHERE version_id=?)", (version_id, version_id))
        db.execute("UPDATE wb_ml_proposals SET result=NULL,status='data_unavailable',fencing=fencing+1,lease_owner=NULL,lease_until=NULL WHERE version_id=? OR parent_job_id IN (SELECT job_id FROM wb_ml_job_sources WHERE version_id=?)", (version_id, version_id))
    # Register legacy known job paths after reclamation. Unknown copies are never guessed.
    for job in jobs:
        try:
            register_job_files(job)
        except (ValueError, OSError) as error:
            failures.append({"job_id": job["id"], "code": getattr(error, "code", "derived_inventory_failed")})
    if not policy.remove_originals:
        remaining.append("source_assets_retained_without_disposal_consent")
    else:
        for source in json.loads(row["manifest"]).get("input_assets", []):
            with connection(principal) as db:
                db.execute("BEGIN IMMEDIATE")
                worker_only(db)
                asset = db.execute("SELECT * FROM wb_assets WHERE id=? AND tenant=? AND owner=?",
                                   (source["id"], principal.tenant, principal.actor)).fetchone()
                disposal = db.execute("SELECT * FROM wb_asset_disposals WHERE asset_id=? AND tenant=? AND owner=?",
                                      (source["id"], principal.tenant, principal.actor)).fetchone()
                if asset:
                    aliases = db.execute("SELECT id FROM wb_assets WHERE path=? AND id<>?", (asset["path"], source["id"])).fetchall()
                    if asset["sha256"] != source["sha256"] or aliases or source_pinned(db, source["id"]):
                        remaining.append("shared_or_ungoverned_source_reference")
                        continue
                    db.execute("INSERT INTO wb_asset_disposals(asset_id,version_id,tenant,owner,path,sha256,size,status) VALUES(?,?,?,?,?,?,?,'pending')",
                               (asset["id"], version_id, principal.tenant, principal.actor, asset["path"], asset["sha256"], asset["size"]))
                    # Fence new consumers in the same short, serialized transaction.
                    db.execute("DELETE FROM wb_assets WHERE id=?", (asset["id"],))
                    disposal = dict(asset)
                elif not disposal:
                    failures.append({"asset_id": source["id"], "code": "original_asset_owner_or_inventory_required"})
                    continue
            try:
                delete_registered(disposal)
                with connection(principal) as db:
                    db.execute("UPDATE wb_asset_disposals SET status='deleted' WHERE asset_id=?", (source["id"],))
                removed.append({"asset_id": source["id"]})
            except (ValueError, OSError) as error:
                failures.append({"asset_id": source["id"], "code": getattr(error, "code", "source_cleanup_failed")})
    with connection(principal) as db:
        files = [dict(f) for f in db.execute("SELECT * FROM wb_retention_files WHERE (version_id=? OR job_id IN (SELECT job_id FROM wb_ml_job_sources WHERE version_id=?)) AND status='registered'", (version_id, version_id)).fetchall()]
    for artifact in files:
        if artifact["kind"] == "backup" and (not policy.remove_originals or "shared_or_ungoverned_source_reference" in remaining or any("asset_id" in f for f in failures)):
            remaining.append("registered_backups_retained_with_source")
            continue
        try:
            with connection(principal) as db:
                others = db.execute("SELECT f.version_id,d.run_id FROM wb_retention_files f JOIN wb_dataset_versions d ON d.id=f.version_id WHERE f.path=? AND f.id<>? AND f.status='registered'",
                                    (artifact["path"], artifact["id"])).fetchall()
                if any(not retirement_event(db, d["run_id"], d["version_id"]) for d in others):
                    remaining.append("shared_derived_copy_retained")
                    continue
            delete_registered(artifact)
            with connection(principal) as db:
                db.execute("UPDATE wb_retention_files SET status='deleted' WHERE id=?", (artifact["id"],))
            removed.append({"file_id": artifact["id"], "kind": artifact["kind"]})
        except (ValueError, OSError) as error:
            failures.append({"file_id": artifact["id"], "code": getattr(error, "code", "derived_cleanup_failed")})
    if policy.backup_scope == "external_pending":
        remaining.append("external_backups_and_restore_reconciliation_pending")
    return {"policy_revision": revision, "pending": bool(failures or any(r in remaining for r in
            ["shared_or_ungoverned_source_reference", "shared_derived_copy_retained"])),
            "failures": failures, "remaining": sorted(set(remaining)), "removed": removed}
