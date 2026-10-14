"""File-verified admission and split preview; never imports sklearn or fits."""

from app.store import connection
from app.workbench.data.datasets import (
    DatasetInvalid,
    _read_artifact,
    snapshot_metadata,
    validate_machine,
    version_detail,
)
from app.workbench.data.governance import parse_machine_values
from app.workbench.ml.contracts import ExplorationPlan, digest
from app.workbench.ml.repository import validate_reference
from app.workbench.ml.split import make_split


def admitted_data(plan, principal):
    with connection(principal) as db:
        row = validate_reference(db, plan, principal)
        metadata = snapshot_metadata(db, row)
    detail = version_detail(row, metadata)
    if detail["verification"] != "verified" or detail["eligibility"]["preprocessing_provenance"] != "verified_structural":
        raise DatasetInvalid("dataset_admission_failed")
    if detail["dataset_ref"]["file_sha256"] != plan.dataset_ref.file_sha256:
        raise DatasetInvalid("dataset_reference_changed")
    artifact = next(a for a in metadata["artifacts"] if a["id"] == detail["machine_artifact_id"])
    data = validate_machine(_read_artifact(artifact), plan.dataset_ref.logical_hash)
    parse_machine_values(data)
    rows = data["rows"]
    if isinstance(plan, ExplorationPlan):
        if not 20 <= len(rows) <= 20000:
            raise DatasetInvalid("exploration_sample_limit")
        split = {"plan_hash": plan.digest(), "parts": {"train": [r["__wb_row_id"] for r in rows], "validation": [], "test": []}, "meaning": "unlabeled_full_dataset_no_holdout_accuracy"}
        split["hash"] = digest(split)
    else:
        split = make_split(rows, plan)
    lookup = {r["__wb_row_id"]: r for r in rows}
    train = [lookup[i] for i in split["parts"]["train"]]
    if any(all(r[f.name] is None for r in train) for f in plan.features):
        raise DatasetInvalid("all_null_training_feature")
    width = sum(1 if f.kind == "numeric" else len({str(r[f.name]) for r in train}) + 1 for f in plan.features)
    if width > plan.budget.encoded_features or width * len(train) * 64 > plan.budget.memory_mb * 1024**2:
        raise DatasetInvalid("encoded_feature_or_memory_budget")
    return rows, split


def prediction_data(plan, version_id, principal, expected_governance=None):
    from app.workbench.data.datasets import visible_version
    from app.workbench.data.governance import require_purpose

    with connection(principal) as db:
        row = visible_version(db, version_id, principal)
        if row["owner"] != principal.actor:
            raise DatasetInvalid("prediction_dataset_owner_required")
        dictionary = require_purpose(db, version_id, principal, "predict", expected_governance)
        metadata = snapshot_metadata(db, row)
        governance = db.execute("SELECT payload_hash FROM wb_data_governance_revisions WHERE version_id=? ORDER BY revision DESC LIMIT 1", (version_id,)).fetchone()[0]
    detail = version_detail(row, metadata)
    if detail["verification"] != "verified":
        raise DatasetInvalid("prediction_dataset_unverified")
    fields = {f.name: f for f in dictionary.columns}
    for feature in plan.features:
        field = fields.get(feature.name)
        if not field or field.role != "feature" or field.privacy not in {"public", "internal"} or field.available_at != "before_prediction" or field.unit != feature.unit:
            raise DatasetInvalid("prediction_feature_policy_or_unit_mismatch")
        if field.logical_dtype != ("decimal" if feature.kind == "numeric" else "string"):
            raise DatasetInvalid("prediction_feature_type_mismatch")
    artifact = next(a for a in metadata["artifacts"] if a["id"] == detail["machine_artifact_id"])
    data = validate_machine(_read_artifact(artifact), detail["dataset_ref"]["logical_hash"])
    parse_machine_values(data)
    if not 1 <= len(data["rows"]) <= 20000:
        raise DatasetInvalid("prediction_sample_limit")
    return data["rows"], {**detail["dataset_ref"], "governance_hash": governance}
