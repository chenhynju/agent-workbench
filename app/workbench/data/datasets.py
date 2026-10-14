"""Authorized immutable machine-data bridge; no model fitting or raw sample exposure."""

import hashlib
import json
import math
import time
from decimal import Decimal, InvalidOperation

from fastapi import HTTPException

from app.security import report_digest
from app.workbench.data.contracts import DataPlan
from app.workbench.storage import safe_path

MAX_BYTES = 20_000_000
MAX_ROWS = 100_000
MAX_COLUMNS = 100
MAX_CELLS = 2_000_000


class DatasetInvalid(ValueError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def logical_hash(rows):
    # v1 intentionally uses Python's DEFAULT separators and includes source row IDs.
    return hashlib.sha256(json.dumps(rows, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def validate_machine(data, expected_hash):
    if not isinstance(data, dict):
        raise DatasetInvalid("invalid_machine_format")
    columns, rows = data.get("columns"), data.get("rows")
    if (
        not isinstance(columns, list) or not 0 < len(columns) <= MAX_COLUMNS
        or any(not isinstance(c, str) or not c or len(c) > 200 for c in columns)
        or len(set(columns)) != len(columns)
        or not isinstance(rows, list) or len(rows) > MAX_ROWS
        or len(rows) * len(columns) > MAX_CELLS
    ):
        raise DatasetInvalid("invalid_shape_or_limit")
    for key in ("numeric_columns", "date_columns"):
        names = data.get(key, [])
        if not isinstance(names, list) or any(not isinstance(c, str) for c in names):
            raise DatasetInvalid("invalid_column_types")
        if len(set(names)) != len(names) or not set(names) <= set(columns):
            raise DatasetInvalid("invalid_column_types")
    if set(data.get("numeric_columns", [])) & set(data.get("date_columns", [])):
        raise DatasetInvalid("invalid_column_types")
    row_ids = set()
    for row in rows:
        if not isinstance(row, dict) or not set(columns) <= set(row):
            raise DatasetInvalid("invalid_machine_row")
        if set(row) - set(columns) - {"__wb_row_id", "__wb_join_row_id"}:
            raise DatasetInvalid("unexpected_machine_columns")
        identifier = row.get("__wb_row_id")
        if not isinstance(identifier, str) or not identifier or len(identifier) > 300 or identifier in row_ids:
            raise DatasetInvalid("invalid_source_row_id")
        row_ids.add(identifier)
        for value in row.values():
            if value is not None and (type(value) not in (str, int, float, bool) or len(str(value)) > 20_000):
                raise DatasetInvalid("invalid_machine_value")
            if isinstance(value, float) and not math.isfinite(value):
                raise DatasetInvalid("non_finite_or_invalid_numeric")
        for name in data.get("numeric_columns", []):
            value = row[name]
            if value is None:
                continue
            try:
                if isinstance(value, bool) or not Decimal(str(value)).is_finite():
                    raise InvalidOperation()
            except (InvalidOperation, ValueError):
                raise DatasetInvalid("non_finite_or_invalid_numeric") from None
    if data.get("content_hash") != expected_hash or logical_hash(rows) != expected_hash:
        raise DatasetInvalid("logical_hash_mismatch")
    return data


def machine_schema(data):
    """Preserve numeric strings/IDs. Business role and privacy require explicit review."""
    numeric, dates = set(data.get("numeric_columns", [])), set(data.get("date_columns", []))
    return {
        "schema_version": 1,
        "columns": [
            {
                "name": name,
                "logical_dtype": "decimal" if name in numeric else "datetime" if name in dates else "string",
                "nullable": any(row[name] is None for row in data["rows"]),
                "role": "source_identifier" if name.startswith("__wb_") else "unassigned",
                "unit": None, "precision": "preserved" if name in numeric else None,
                "privacy": "unreviewed", "available_at": None,
            }
            for name in data["columns"]
        ],
        "row_id": "__wb_row_id",
        "row_id_is_feature": False,
    }


def _read_artifact(artifact):
    try:
        path = safe_path(artifact["path"])
        if not 0 < artifact["size"] <= MAX_BYTES or path.stat().st_size != artifact["size"]:
            raise DatasetInvalid("artifact_size_mismatch")
        with path.open("rb") as stream:
            content = stream.read(MAX_BYTES + 1)
        if len(content) > MAX_BYTES or hashlib.sha256(content).hexdigest() != artifact["sha256"]:
            raise DatasetInvalid("file_hash_mismatch")
        return json.loads(content)
    except (OSError, ValueError, UnicodeError) as error:
        if isinstance(error, DatasetInvalid):
            raise
        raise DatasetInvalid("artifact_unavailable_or_invalid") from None


def visible_version(db, identifier, principal):
    row = db.execute(
        "SELECT d.*,r.status AS source_status,r.requester AS source_owner FROM wb_dataset_versions d "
        "JOIN runs r ON r.id=d.run_id AND r.tenant=d.tenant "
        "WHERE d.id=? AND d.tenant=? AND r.workflow_version=4",
        (identifier, principal.tenant),
    ).fetchone()
    if not row or (principal.visibility == "self" and (
        row["owner"] != principal.actor or row["source_owner"] != principal.actor
    )):
        raise HTTPException(404, "数据版本不存在或无权查看")
    from app.workbench.data.retention import retirement_event

    if retirement_event(db, row["run_id"], identifier):
        raise HTTPException(410, "数据版本已退役")
    return dict(row)


def summary(row):
    try:
        manifest = json.loads(row["manifest"])
        if not isinstance(manifest, dict):
            manifest = {}
    except (ValueError, TypeError):
        manifest = {}
    count = manifest.get("row_count")
    return {
        "id": row["id"], "run_id": row["run_id"], "owner": row["owner"], "created": row["created"],
        "logical_hash": row["content_hash"], "row_count": count if type(count) is int else None,
        "verification": "not_checked", "office_compatibility": "not_checked",
    }


def snapshot_metadata(db, row):
    """Resolve references with tenant/RLS authorization before touching files."""
    artifacts = [dict(item) for item in db.execute(
        "SELECT * FROM wb_outputs WHERE run_id=? AND name IN ('dataset.json','report.xlsx')", (row["run_id"],)
    ).fetchall()]
    plan = db.execute("SELECT * FROM wb_data_plans WHERE run_id=? AND tenant=?",
                      (row["run_id"], row["tenant"])).fetchone()
    assets = {}
    try:
        inputs = json.loads(row["manifest"]).get("input_assets", [])
        if isinstance(inputs, list) and len(inputs) <= 5:
            for source in inputs:
                asset = db.execute("SELECT id,sha256 FROM wb_assets WHERE id=? AND tenant=?",
                                   (source["id"], row["tenant"])).fetchone()
                if asset:
                    assets[asset["id"]] = dict(asset)
    except (ValueError, KeyError, TypeError, AttributeError):
        pass
    governance = db.execute(
        "SELECT * FROM wb_data_governance_revisions WHERE version_id=? AND tenant=? ORDER BY revision DESC LIMIT 1",
        (row["id"], row["tenant"]),
    ).fetchone()
    return {"artifacts": artifacts, "plan": dict(plan) if plan else None, "assets": assets,
            "governance": dict(governance) if governance else None}


def version_detail(row, metadata):
    result = summary(row)
    result.update(schema=None, profile=None, dataset_ref=None, lineage=None,
                  retention_policy={"status": "not_configured"},
                  capabilities={"train": False, "reason": "ml_execution_not_available"})
    try:
        governance = metadata.get("governance")
        if governance:
            from app.workbench.data.governance import Dictionary

            try:
                dictionary = Dictionary.model_validate_json(governance["payload"])
                if report_digest(json.loads(governance["payload"])) != governance["payload_hash"] or dictionary.expires_at != governance["expires_at"]:
                    raise DatasetInvalid("governance_hash_mismatch")
            except ValueError:
                raise DatasetInvalid("governance_hash_mismatch") from None
            expired = dictionary.expires_at <= time.time()
            result["retention_policy"] = {"status": "expired" if expired else "configured",
                                          "expires_at": dictionary.expires_at}
            if expired:
                raise DatasetInvalid("retention_expired")
            if "view" not in dictionary.allowed_purposes:
                raise DatasetInvalid("usage_not_authorized")
        if row["source_status"] != "completed":
            raise DatasetInvalid("source_not_completed")
        manifest = json.loads(row["manifest"])
        if not isinstance(manifest, dict):
            raise DatasetInvalid("requires_migration")
        if manifest.get("hash_version", 1) != 1:
            raise DatasetInvalid("requires_migration")
        if manifest.get("content_hash") != row["content_hash"] or manifest.get("logical_hash", row["content_hash"]) != row["content_hash"]:
            raise DatasetInvalid("logical_hash_mismatch")
        # Only a registered output of THIS source run may be resolved; never guess disk paths.
        artifact_id = manifest.get("machine_artifact_id")
        artifact = next((a for a in metadata["artifacts"] if a["name"] == "dataset.json"
                         and (not artifact_id or a["id"] == artifact_id)), None)
        if not artifact or (not artifact_id and manifest.get("artifact") != "dataset.json"):
            raise DatasetInvalid("requires_migration")
        if manifest.get("file_sha256", artifact["sha256"]) != artifact["sha256"]:
            raise DatasetInvalid("file_hash_mismatch")
        data = validate_machine(_read_artifact(artifact), row["content_hash"])
        if manifest.get("row_count") != len(data["rows"]):
            raise DatasetInvalid("row_count_mismatch")
        schema = machine_schema(data)
        schema_hash = report_digest(schema)
        if manifest.get("schema_hash", schema_hash) != schema_hash or manifest.get("schema", schema) != schema:
            raise DatasetInvalid("schema_hash_mismatch")
        plan = metadata["plan"]
        if plan:
            DataPlan.model_validate_json(plan["payload"])
        provenance = bool(plan and plan["status"] == "completed"
                          and plan["confirmed_hash"] == plan["payload_hash"] == manifest.get("plan_hash")
                          and report_digest(json.loads(plan["payload"])) == plan["payload_hash"])
        inputs = manifest.get("input_assets")
        if not isinstance(inputs, list) or not inputs or len(inputs) > 5:
            raise DatasetInvalid("requires_migration")
        for source in inputs:
            asset = metadata["assets"].get(source["id"])
            if not asset or asset["sha256"] != source["sha256"]:
                raise DatasetInvalid("source_asset_unavailable")
        profile = {
            "row_count": len(data["rows"]), "column_count": len(data["columns"]),
            "columns": [{"name": column, "missing_count": sum(r[column] is None for r in data["rows"]),
                         "all_null": all(r[column] is None for r in data["rows"])} for column in data["columns"]],
        }
        reasons = ["goal_label_and_prediction_time_required", "privacy_and_usage_review_required"]
        if not provenance:
            reasons.append("preprocessing_provenance_unknown")
        if not data["rows"]:
            reasons.append("empty_dataset")
        elif len(data["rows"]) < 100:
            reasons.append("insufficient_supervised_samples")
        if any(c["all_null"] for c in profile["columns"]):
            reasons.append("all_null_columns")
        result.update(
            verification="verified", schema=schema, profile=profile,
            dataset_ref={"version_id": row["id"], "logical_hash": row["content_hash"],
                         "file_sha256": artifact["sha256"], "schema_hash": schema_hash},
            machine_artifact_id=artifact["id"], cleaning_plan_hash=manifest.get("plan_hash"),
            compatibility="native" if artifact_id else "verified_legacy",
            lineage={"run_id": row["run_id"], "input_assets": inputs},
            eligibility={"status": "needs_review", "reasons": reasons,
                         "preprocessing_provenance": "verified_structural" if provenance else "unknown"},
        )
        office = next((a for a in metadata["artifacts"] if a["name"] == "report.xlsx"), None)
        if office:
            result["office_compatibility"] = json.loads(office["validation"]).get("acceptance", "not_checked")
    except (DatasetInvalid, ValueError, KeyError, TypeError) as error:
        code = error.code if isinstance(error, DatasetInvalid) else "requires_migration"
        result.update(verification="blocked", schema=None, profile=None, dataset_ref=None, lineage=None,
                      eligibility={"status": "blocked", "reasons": [code]})
    return result
