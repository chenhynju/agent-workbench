"""Versioned dictionaries. Never rewrite cleaning manifests or v1 row hashes."""

import json
import math
import time
import uuid
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.security import report_digest
from app.workbench.data.datasets import DatasetInvalid, machine_schema, visible_version


class FieldDictionary(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    name: str = Field(min_length=1, max_length=200)
    logical_dtype: Literal["string", "decimal", "datetime"]
    role: Literal["feature", "target", "entity", "time", "excluded", "unassigned"] = "unassigned"
    unit: str | None = Field(default=None, max_length=100)
    definition: str | None = Field(default=None, max_length=1000)
    privacy: Literal["public", "internal", "sensitive", "unreviewed"] = "unreviewed"
    available_at: Literal["before_prediction", "after_prediction", "unknown"] = "unknown"
    label_definition: str | None = Field(default=None, max_length=1000)


class Dictionary(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    schema_version: Literal[1] = 1
    columns: list[FieldDictionary] = Field(min_length=1, max_length=100)
    allowed_purposes: list[Literal["view", "train", "llm_profile", "export_raw", "export_model", "predict"]]
    expires_at: float = Field(gt=0, allow_inf_nan=False)

    @model_validator(mode="after")
    def unique(self):
        if len({c.name for c in self.columns}) != len(self.columns):
            raise ValueError("duplicate_dictionary_columns")
        if len(set(self.allowed_purposes)) != len(self.allowed_purposes):
            raise ValueError("duplicate_purposes")
        for column in self.columns:
            if column.role == "target" and not column.label_definition:
                raise ValueError("target_label_definition_required")
            if column.role == "feature" and column.available_at != "before_prediction":
                raise ValueError("feature_availability_required")
        return self


def backfill_verified(db, row, detail, principal):
    """Explicit bounded backfill. Caller reads files before opening this write transaction."""
    visible_version(db, row["id"], principal)
    if detail["verification"] != "verified":
        return {"status": "requires_migration", "reasons": detail["eligibility"]["reasons"]}
    # Compare the snapshot again; do not publish against concurrent source changes.
    current = db.execute("SELECT * FROM wb_dataset_versions WHERE id=? AND tenant=?",
                         (row["id"], principal.tenant)).fetchone()
    if current["manifest"] != row["manifest"] or current["content_hash"] != row["content_hash"]:
        raise DatasetInvalid("dataset_changed_during_backfill")
    payload = json.dumps(detail["schema"], ensure_ascii=False, sort_keys=True)
    identifier = str(uuid.uuid4())
    db.execute("INSERT OR IGNORE INTO wb_dataset_schemas"
               "(id,version_id,tenant,owner,schema_version,payload,schema_hash,source_hash) VALUES(?,?,?,?,1,?,?,?)",
               (identifier, row["id"], row["tenant"], row["owner"], payload,
                report_digest(detail["schema"]), row["content_hash"]))
    saved = db.execute("SELECT * FROM wb_dataset_schemas WHERE version_id=? AND tenant=? AND schema_version=1",
                       (row["id"], principal.tenant)).fetchone()
    if saved["schema_hash"] != report_digest(detail["schema"]) or saved["source_hash"] != row["content_hash"]:
        raise DatasetInvalid("persisted_schema_mismatch")
    try:
        if json.loads(saved["payload"]) != detail["schema"]:
            raise DatasetInvalid("persisted_schema_mismatch")
    except (ValueError, TypeError):
        raise DatasetInvalid("persisted_schema_mismatch") from None
    return {"status": "verified", "schema_id": saved["id"], "schema_hash": saved["schema_hash"]}


def publish_dictionary(db, version_id, principal, dictionary, expected_revision):
    """Owner operation, CAS revision under caller's short serialized transaction."""
    dictionary = Dictionary.model_validate_json(dictionary.model_dump_json())
    row = visible_version(db, version_id, principal)
    if row["owner"] != principal.actor:
        raise DatasetInvalid("dictionary_owner_required")
    structural = db.execute("SELECT * FROM wb_dataset_schemas WHERE version_id=? AND tenant=?",
                            (version_id, principal.tenant)).fetchone()
    if not structural:
        raise DatasetInvalid("verified_schema_backfill_required")
    try:
        structural_payload = json.loads(structural["payload"])
        if report_digest(structural_payload) != structural["schema_hash"] or structural["source_hash"] != row["content_hash"]:
            raise DatasetInvalid("persisted_schema_mismatch")
        fields = structural_payload["columns"]
    except (ValueError, KeyError, TypeError):
        raise DatasetInvalid("persisted_schema_mismatch") from None
    if [(c.name, c.logical_dtype) for c in dictionary.columns] != [(c["name"], c["logical_dtype"]) for c in fields]:
        raise DatasetInvalid("dictionary_structure_mismatch")
    latest = db.execute("SELECT revision FROM wb_data_governance_revisions WHERE version_id=? AND tenant=? "
                        "ORDER BY revision DESC LIMIT 1", (version_id, principal.tenant)).fetchone()
    revision = latest["revision"] if latest else 0
    if revision != expected_revision:
        raise DatasetInvalid("governance_revision_conflict")
    if dictionary.expires_at <= time.time():
        raise DatasetInvalid("retention_expired")
    payload = dictionary.model_dump(mode="json")
    digest = report_digest(payload)
    db.execute("INSERT INTO wb_data_governance_revisions"
               "(id,version_id,tenant,owner,revision,payload,payload_hash,expires_at) VALUES(?,?,?,?,?,?,?,?)",
               (str(uuid.uuid4()), version_id, row["tenant"], row["owner"], revision + 1,
                json.dumps(payload, ensure_ascii=False), digest, dictionary.expires_at))
    return {"revision": revision + 1, "governance_hash": digest}


def require_purpose(db, version_id, principal, purpose, expected_hash=None, now=None):
    visible_version(db, version_id, principal)
    row = db.execute("SELECT * FROM wb_data_governance_revisions WHERE version_id=? AND tenant=? "
                     "ORDER BY revision DESC LIMIT 1", (version_id, principal.tenant)).fetchone()
    if not row:
        raise DatasetInvalid("usage_not_authorized")
    try:
        if report_digest(json.loads(row["payload"])) != row["payload_hash"]:
            raise DatasetInvalid("governance_hash_mismatch")
        dictionary = Dictionary.model_validate_json(row["payload"])
        if dictionary.expires_at != row["expires_at"]:
            raise DatasetInvalid("governance_hash_mismatch")
    except (ValueError, TypeError):
        raise DatasetInvalid("governance_hash_mismatch") from None
    if dictionary.expires_at <= (time.time() if now is None else now):
        raise DatasetInvalid("retention_expired")
    if expected_hash and expected_hash != row["payload_hash"]:
        raise DatasetInvalid("governance_changed")
    if purpose not in dictionary.allowed_purposes:
        raise DatasetInvalid("usage_not_authorized")
    return dictionary


def parse_machine_values(data):
    """Return a separate typed copy: Decimal/ISO datetime; IDs/formulas remain original strings."""
    schema = machine_schema(data)
    parsed = []
    for row in data["rows"]:
        copy = dict(row)
        for column in schema["columns"]:
            name, kind = column["name"], column["logical_dtype"]
            value = row[name]
            if value is None:
                continue
            try:
                if kind == "decimal":
                    copy[name] = Decimal(str(value))
                    if isinstance(value, bool) or not copy[name].is_finite() or not math.isfinite(float(copy[name])):
                        raise ValueError()
                elif kind == "datetime":
                    if not isinstance(value, str):
                        raise ValueError()
                    copy[name] = datetime.fromisoformat(value.replace("Z", "+00:00"))
            except (ValueError, OverflowError, InvalidOperation):
                raise DatasetInvalid("invalid_typed_machine_value") from None
        parsed.append(copy)
    return parsed


def enforce_run_access(db, run_id, principal, purpose):
    """Preserve ungoverned Office access; enforce configured view/export policies."""
    versions = db.execute("SELECT id FROM wb_dataset_versions WHERE run_id=? AND tenant=?",
                          (run_id, principal.tenant)).fetchall()
    for version in versions:
        from app.workbench.data.retention import retirement_event

        if retirement_event(db, run_id, version["id"]):
            raise DatasetInvalid("data_unavailable")
        configured = db.execute(
            "SELECT 1 FROM wb_data_governance_revisions WHERE version_id=? AND tenant=? LIMIT 1",
            (version["id"], principal.tenant),
        ).fetchone()
        if configured:
            require_purpose(db, version["id"], principal, purpose)


def enforce_run_download(db, run_id, principal):
    enforce_run_access(db, run_id, principal, "export_raw")
