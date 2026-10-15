"""Authorized, bounded experiment archives built by the independent control worker."""
import base64
import hashlib
import json
import time
import zipfile
from pathlib import Path

from app.security import Principal
from app.store import connection
from app.workbench.data.datasets import (
    DatasetInvalid,
    _read_artifact,
    snapshot_metadata,
    validate_machine,
    version_detail,
    visible_version,
)
from app.workbench.data.governance import require_purpose
from app.workbench.ml.contracts import parse_plan
from app.workbench.ml.jobs import owned_job
from app.workbench.ml.repository import owned_plan
from app.workbench.storage import directory, safe_path


def aggregate(value):
    if isinstance(value, dict):
        return {k: aggregate(v) for k, v in value.items() if k not in {"frozen", "frozen_sha256", "errors", "predictions", "row_ids", "labels", "projection", "scores", "flags"}}
    return value


def build(job, pool):
    started = time.process_time()
    principal = Principal(job["tenant"], job["owner"])
    packet = json.loads(safe_path(job["input_ref"]).read_bytes())
    mode = packet["archive_mode"]
    with connection(principal) as db:
        parent = owned_job(db, packet["parent_job_id"], principal)
        plan = parse_plan(owned_plan(db, parent["plan_id"], principal)["payload"])
        if parent["status"] != "completed" or parent["plan_hash"] != job["plan_hash"] or parent["phase"] not in {"train", "explore"}:
            raise DatasetInvalid("completed_model_required")
        require_purpose(db, plan.dataset_ref.version_id, principal, "export_model", plan.dataset_ref.governance_hash)
        if mode == "complete":
            require_purpose(db, plan.dataset_ref.version_id, principal, "export_raw", plan.dataset_ref.governance_hash)
        row = visible_version(db, plan.dataset_ref.version_id, principal)
        metadata = snapshot_metadata(db, row)
        cleaning = dict(db.execute("SELECT * FROM wb_data_plans WHERE run_id=?", (row["run_id"],)).fetchone())
        sources = [dict(db.execute("SELECT * FROM wb_assets WHERE id=? AND tenant=? AND owner=?", (item["id"], principal.tenant, principal.actor)).fetchone() or {}) for item in json.loads(row["manifest"])["input_assets"]]
        related = [dict(r) for r in db.execute("SELECT * FROM wb_ml_jobs WHERE plan_id=? AND plan_hash=? AND status='completed' AND phase IN ('train','test','predict','explore') ORDER BY created_at", (parent["plan_id"], parent["plan_hash"])).fetchall()]
    output = json.loads(parent["result"])
    members = {"experiment-plan.json": plan.model_dump_json().encode(), "cleaning-plan.json": cleaning["payload"].encode(),
               "model.bin": base64.b64decode(output["frozen"], validate=True), "dataset-reference.json": json.dumps(plan.dataset_ref.model_dump(mode="json")).encode()}
    if hashlib.sha256(members["model.bin"]).hexdigest() != output["frozen_sha256"]:
        raise DatasetInvalid("internal_model_hash_mismatch")
    missing = []
    runtime = output.get("runtime", {})
    if not runtime.get("source_hashes") or runtime.get("image") != pool.image:
        missing.append("actual_executed_source_or_qualified_environment_unavailable")
    else:
        source_root = Path(pool.config["source_root"])
        if not source_root.resolve().is_relative_to(Path(__file__).resolve().parents[3] / ".test-runs"):
            raise DatasetInvalid("execution_source_outside_qualification_root")
        for name, checksum in runtime["source_hashes"].items():
            if Path(name).name != name or not name.endswith(".py"):
                raise DatasetInvalid("execution_source_reference_invalid")
            contents = (source_root / name).read_bytes()
            if hashlib.sha256(contents).hexdigest() != checksum:
                raise DatasetInvalid("executed_source_hash_changed")
            members["source/app/workbench/ml/" + name] = contents
    members["environment.json"] = json.dumps(runtime or {"status": "missing_execution_environment"}, indent=2).encode()
    lock = runtime.get("dependency_lock", {}).get("wheels", {})
    members["requirements.lock"] = ("\n".join(filename.split("-")[0].replace("_", "-") + "==" + filename.split("-")[1] + " --hash=sha256:" + checksum for filename, checksum in sorted(lock.items())) + "\n").encode()
    if mode == "complete":
        for index, source in enumerate(sources):
            if not source:
                missing.append("original_asset_unavailable")
                continue
            contents = safe_path(source["path"]).read_bytes()
            if len(contents) > 20_000_000 or hashlib.sha256(contents).hexdigest() != source["sha256"]:
                raise DatasetInvalid("original_asset_hash_mismatch")
            suffix = Path(source["name"]).suffix.lower()
            if suffix not in {".csv", ".xlsx"}:
                raise DatasetInvalid("unsupported_replay_original")
            members[f"originals/{index}{suffix}"] = contents
        detail = version_detail(row, metadata)
        if detail["verification"] != "verified":
            raise DatasetInvalid("dataset_unavailable")
        artifact = next(a for a in metadata["artifacts"] if a["id"] == detail["machine_artifact_id"])
        data = validate_machine(_read_artifact(artifact), plan.dataset_ref.logical_hash)
        members["cleaned/dataset.json"] = json.dumps(data, ensure_ascii=False, indent=2).encode()
        manifest = json.loads(row["manifest"])
        cleaning_source = manifest.get("executed_source")
        if not cleaning_source:
            missing.append("actual_cleaning_source_not_recorded_for_legacy_version")
        else:
            from app.workbench.ml.provenance import FILES
            for name, encoded in cleaning_source.items():
                if name not in FILES:
                    raise DatasetInvalid("cleaning_source_reference_invalid")
                members["source/" + name] = base64.b64decode(encoded, validate=True)
    else:
        missing.extend(["original_input_bytes", "cleaned_dataset_bytes", "row_level_metrics_and_predictions"])
    included_jobs = set()
    for candidate in related:
        if not candidate["result"]:
            continue
        if candidate["phase"] in {"train", "explore"} and candidate["id"] != parent["id"]:
            continue
        if candidate["phase"] in {"test", "predict"}:
            execution_packet = json.loads(safe_path(candidate["input_ref"]).read_bytes())
            if execution_packet.get("frozen_sha256") != output["frozen_sha256"]:
                continue
        result = json.loads(candidate["result"])
        included_jobs.add(candidate['id'])
        reference = result.get("prediction_ref")
        if reference and mode == "complete":
            with connection(principal) as db:
                require_purpose(db, reference["version_id"], principal, "export_raw", reference["governance_hash"])
            if reference["version_id"] != plan.dataset_ref.version_id:
                prefix = "prediction-inputs/" + reference["version_id"] + "/"
                if prefix + "dataset-reference.json" not in members:
                    with connection(principal) as db:
                        prediction_row = visible_version(db, reference["version_id"], principal)
                        prediction_metadata = snapshot_metadata(db, prediction_row)
                        cleaning_row = db.execute("SELECT payload FROM wb_data_plans WHERE run_id=?", (prediction_row["run_id"],)).fetchone()
                        prediction_manifest = json.loads(prediction_row["manifest"])
                        inputs = [dict(db.execute("SELECT * FROM wb_assets WHERE id=? AND tenant=? AND owner=?", (source["id"], principal.tenant, principal.actor)).fetchone() or {}) for source in prediction_manifest["input_assets"]]
                    verified = version_detail(prediction_row, prediction_metadata)
                    if verified["verification"] != "verified" or verified["dataset_ref"]["logical_hash"] != reference["logical_hash"]:
                        raise DatasetInvalid("prediction_archive_source_changed")
                    members[prefix + "dataset-reference.json"] = json.dumps(reference).encode()
                    members[prefix + "cleaning-plan.json"] = cleaning_row["payload"].encode()
                    artifact = next(a for a in prediction_metadata["artifacts"] if a["id"] == verified["machine_artifact_id"])
                    members[prefix + "cleaned/dataset.json"] = json.dumps(validate_machine(_read_artifact(artifact), reference["logical_hash"]), ensure_ascii=False, indent=2).encode()
                    for index, source in enumerate(inputs):
                        if not source:
                            raise DatasetInvalid("prediction_original_unavailable")
                        data = safe_path(source["path"]).read_bytes()
                        if len(data) > 10_000_000 or hashlib.sha256(data).hexdigest() != source["sha256"]:
                            raise DatasetInvalid("prediction_original_hash_mismatch")
                        members[prefix + f"originals/{index}" + Path(source["name"]).suffix.lower()] = data
                    if not prediction_manifest.get("executed_source"):
                        raise DatasetInvalid("prediction_actual_cleaning_source_unavailable")
                    members[prefix + "cleaning-source.json"] = json.dumps(prediction_manifest["executed_source"]).encode()
        result = {k: v for k, v in result.items() if k not in {"frozen", "frozen_sha256"}} if mode == "complete" else aggregate(result)
        members[f"results/{candidate['phase']}-{candidate['id']}.json"] = json.dumps(result, ensure_ascii=False, allow_nan=False).encode()
    with connection(principal) as db:
        placeholders = ','.join('?' for _ in included_jobs) or 'NULL'
        reports = [dict(r) for r in db.execute("SELECT id,parent_job_id,result FROM wb_ml_proposals WHERE tenant=? AND owner=? AND kind='report' AND status='ready' AND parent_job_id IN (" + placeholders + ") ORDER BY created_at DESC LIMIT 11", (principal.tenant, principal.actor, *sorted(included_jobs))).fetchall()]
    if len(reports) > 10:
        raise DatasetInvalid('archive_report_count_limit')
    for report in reports:
        if report['parent_job_id'] not in included_jobs:
            continue
        reviewed = json.loads(report['result'])
        office = reviewed.get('office', {})
        if not reviewed.get('review', {}).get('accepted') or office.get('status') != 'generated':
            continue
        prefix = 'reports/' + report['id'] + '/'
        members[prefix + 'report.json'] = json.dumps(reviewed, ensure_ascii=False).encode()
        if not office.get('execution'):
            missing.append('report_execution_source_not_recorded:' + report['id'])
        artifacts = office.get('files', [])
        required = {'workbook.xlsx', 'document.docx', 'presentation.pptx', 'report.md'}
        if len(artifacts) != len(required) or {item.get('name') for item in artifacts} != required:
            raise DatasetInvalid('report_archive_artifact_set_incomplete')
        for artifact in artifacts:
            name = artifact['name']
            if name not in {'workbook.xlsx', 'document.docx', 'presentation.pptx', 'report.md'}:
                raise DatasetInvalid('report_archive_artifact_invalid')
            data = safe_path(str(directory(report['id']) / name)).read_bytes()
            if len(data) != artifact['size'] or hashlib.sha256(data).hexdigest() != artifact['sha256']:
                raise DatasetInvalid('report_archive_artifact_hash_mismatch')
            members[prefix + name] = data
    if len(members) > 198:
        raise DatasetInvalid('archive_member_limit')
    if mode == "complete" and missing:
        raise DatasetInvalid("complete_archive_missing_inputs:" + ",".join(missing))
    steps = "1. Verify manifest SHA256 for every member.\n2. Recreate the recorded immutable CPU environment with pinned dependencies.\n3. Replay cleaning from originals using cleaning-plan.json; verify v1 row hash.\n4. Verify plan and split, train only train/validation in separate no-network container.\n5. Freeze validation selection. Execute heldout test in a fresh container.\n6. Predict the governed new version; compare metrics and row IDs.\nReference packages cannot replay without their explicitly missing inputs. Production training remains disabled.\n"
    members["OPERATIONS.txt"] = steps.encode()
    manifest = {"schema_version": 1, "mode": mode, "missing_inputs": missing, "job_id": parent["id"],
                "members": {name: hashlib.sha256(contents).hexdigest() for name, contents in members.items()}}
    if sum(len(contents) for contents in members.values()) > 20_000_000:
        raise DatasetInvalid("archive_size_limit")
    path = safe_path(job["input_ref"]).parent / (job["id"] + ".zip")
    with zipfile.ZipFile(path, "x", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, contents in members.items():
            archive.writestr(name, contents)
        archive.writestr("manifest.json", json.dumps(manifest, indent=2))
    return {"archive": {"mode": mode, "missing_inputs": missing, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "size": path.stat().st_size}, "cpu_seconds": time.process_time()-started}
