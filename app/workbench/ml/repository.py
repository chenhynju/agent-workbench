"""Short transaction plan revisions/confirmation; callers serialize using BEGIN IMMEDIATE.

No HTTP or provider calls happen here. This is a control core, not an exposed API.
"""

import json
import time
import uuid

from app.security import report_digest
from app.workbench.data.datasets import DatasetInvalid, visible_version
from app.workbench.data.governance import require_purpose
from app.workbench.ml.contracts import ExplorationPlan, digest, parse_plan


def validate_reference(db, plan, principal):
    reference = plan.dataset_ref
    row = visible_version(db, reference.version_id, principal)
    if row["source_status"] != "completed":
        raise DatasetInvalid("source_not_completed")
    if row["owner"] != principal.actor:
        raise DatasetInvalid("plan_dataset_owner_required")
    schema = db.execute("SELECT schema_hash,source_hash FROM wb_dataset_schemas WHERE version_id=? AND tenant=?",
                        (reference.version_id, principal.tenant)).fetchone()
    if not schema or schema["schema_hash"] != reference.schema_hash or row["content_hash"] != reference.logical_hash:
        raise DatasetInvalid("dataset_reference_changed")
    if schema["source_hash"] != row["content_hash"]:
        raise DatasetInvalid("dataset_reference_changed")
    manifest = json.loads(row["manifest"])
    cleaning = db.execute("SELECT * FROM wb_data_plans WHERE run_id=? AND tenant=?", (row["run_id"], principal.tenant)).fetchone()
    if (not cleaning or cleaning["status"] != "completed"
            or cleaning["confirmed_hash"] != cleaning["payload_hash"]
            or cleaning["payload_hash"] != manifest.get("plan_hash")
            or report_digest(json.loads(cleaning["payload"])) != cleaning["payload_hash"]):
        raise DatasetInvalid("preprocessing_provenance_unknown")
    output = db.execute("SELECT sha256 FROM wb_outputs WHERE run_id=? AND name='dataset.json'", (row["run_id"],)).fetchone()
    if not output or output["sha256"] != reference.file_sha256 or manifest["content_hash"] != reference.logical_hash:
        raise DatasetInvalid("dataset_reference_changed")
    dictionary = require_purpose(db, reference.version_id, principal, "train", reference.governance_hash)
    fields = {c.name: c for c in dictionary.columns}
    for feature in plan.features:
        field = fields.get(feature.name)
        if not field or field.role != "feature" or field.available_at != "before_prediction" or field.privacy != feature.privacy:
            raise DatasetInvalid("feature_governance_mismatch")
        if field.unit != feature.unit or (field.logical_dtype == "decimal") != (feature.kind == "numeric"):
            raise DatasetInvalid("feature_governance_mismatch")
        if field.logical_dtype == "datetime":
            raise DatasetInvalid("datetime_feature_requires_derived_version")
    if isinstance(plan, ExplorationPlan):
        return row
    target = fields.get(plan.target)
    if not target or target.role != "target" or target.label_definition != plan.label_definition:
        raise DatasetInvalid("target_governance_mismatch")
    if plan.task == "regression" and (target.logical_dtype != "decimal" or target.unit != plan.target_unit):
        raise DatasetInvalid("target_type_or_unit_mismatch")
    return row


def owned_plan(db, identifier, principal):
    row = db.execute("SELECT * FROM wb_ml_plans WHERE id=? AND tenant=? AND owner=?",
                     (identifier, principal.tenant, principal.actor)).fetchone()
    if not row:
        raise DatasetInvalid("plan_not_visible")
    return dict(row)


def revision_event(db, row, action):
    db.execute("INSERT INTO wb_ml_plan_revisions(id,plan_id,tenant,owner,revision,payload,plan_hash,action) VALUES(?,?,?,?,?,?,?,?)",
               (str(uuid.uuid4()), row["id"], row["tenant"], row["owner"], row["revision"], row["payload"], row["plan_hash"], action))


def create_plan(db, plan, principal, request_key, now=None):
    plan = parse_plan(plan.model_dump_json())
    validate_reference(db, plan, principal)
    request_hash = digest({"plan": plan.model_dump(mode="json"), "actor": principal.actor})
    existing = db.execute("SELECT * FROM wb_ml_plans WHERE tenant=? AND request_key=?", (principal.tenant, request_key)).fetchone()
    if existing:
        if existing["request_hash"] != request_hash or existing["owner"] != principal.actor:
            raise DatasetInvalid("idempotency_conflict")
        return dict(existing)
    row = {"id": str(uuid.uuid4()), "version_id": plan.dataset_ref.version_id, "tenant": principal.tenant,
           "owner": principal.actor, "revision": 1, "payload": plan.model_dump_json(), "plan_hash": plan.digest(),
           "status": "needs_input" if plan.questions else "draft", "expires_at": (time.time() if now is None else now) + 86400,
           "request_key": request_key, "request_hash": request_hash}
    db.execute("INSERT INTO wb_ml_plans(id,version_id,tenant,owner,revision,payload,plan_hash,status,expires_at,request_key,request_hash) "
               "VALUES(?,?,?,?,?,?,?,?,?,?,?)", tuple(row[k] for k in ("id", "version_id", "tenant", "owner", "revision", "payload",
                                                                      "plan_hash", "status", "expires_at", "request_key", "request_hash")))
    revision_event(db, row, "create")
    return owned_plan(db, row["id"], principal)


def revise_plan(db, identifier, principal, plan, expected_revision):
    row = owned_plan(db, identifier, principal)
    if row["revision"] != expected_revision or row["status"] == "consumed":
        raise DatasetInvalid("plan_revision_conflict")
    plan = parse_plan(plan.model_dump_json())
    if row["version_id"] != plan.dataset_ref.version_id:
        raise DatasetInvalid("plan_dataset_immutable")
    validate_reference(db, plan, principal)
    db.execute("UPDATE wb_ml_plans SET revision=?,payload=?,plan_hash=?,status=?,confirmed_hash=NULL,expires_at=? "
               "WHERE id=? AND tenant=? AND owner=? AND revision=?",
               (expected_revision + 1, plan.model_dump_json(), plan.digest(), "needs_input" if plan.questions else "draft",
                time.time() + 86400, identifier, principal.tenant, principal.actor, expected_revision))
    revised = owned_plan(db, identifier, principal)
    revision_event(db, revised, "revise")
    return revised


def confirm_plan(db, identifier, principal, expected_revision, plan_hash, now=None):
    row = owned_plan(db, identifier, principal)
    if row["revision"] != expected_revision or row["plan_hash"] != plan_hash or row["status"] not in {"draft", "confirmed"}:
        raise DatasetInvalid("plan_confirmation_conflict")
    if row["expires_at"] <= (time.time() if now is None else now):
        raise DatasetInvalid("plan_confirmation_expired")
    plan = parse_plan(row["payload"])
    validate_reference(db, plan, principal)
    if plan.confirmable() != plan_hash:
        raise DatasetInvalid("plan_hash_mismatch")
    db.execute("UPDATE wb_ml_plans SET status='confirmed',confirmed_hash=? WHERE id=? AND tenant=? AND owner=?",
               (plan_hash, identifier, principal.tenant, principal.actor))
    return owned_plan(db, identifier, principal)
