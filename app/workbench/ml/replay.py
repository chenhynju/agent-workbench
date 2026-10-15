"""Fixed archive replay: original cleaning, then fresh train/test containers."""
import base64
import hashlib
import json
import math
import time
import zipfile

from app.security import Principal
from app.store import connection
from app.workbench.data.datasets import DatasetInvalid
from app.workbench.data.governance import require_purpose
from app.workbench.ml.contracts import ExperimentPlan, parse_plan
from app.workbench.ml.jobs import owned_job
from app.workbench.ml.split import make_split
from app.workbench.storage import safe_path


def execute(job, pool, heartbeat, register):
    principal = Principal(job["tenant"], job["owner"])
    root = safe_path(job["input_ref"]).parent
    request = json.loads(safe_path(job["input_ref"]).read_bytes())
    with connection(principal) as db:
        parent = owned_job(db, request["archive_job_id"], principal)
    if parent["phase"] != "archive" or parent["status"] != "completed" or parent["plan_hash"] != job["plan_hash"]:
        raise DatasetInvalid("completed_archive_required")
    metadata = json.loads(parent["result"])["archive"]
    if metadata["mode"] != "complete" or metadata["missing_inputs"]:
        raise DatasetInvalid("reference_archive_missing_inputs")
    archive_path = safe_path(parent["input_ref"]).parent / (parent["id"] + ".zip")
    contents = archive_path.read_bytes()
    if len(contents) > 20_000_000 or hashlib.sha256(contents).hexdigest() != metadata["sha256"]:
        raise DatasetInvalid("archive_hash_mismatch")
    with zipfile.ZipFile(archive_path) as archive:
        info = archive.infolist()
        if len(info) > 200 or sum(item.file_size for item in info) > 20_000_000 or len({i.filename for i in info}) != len(info):
            raise DatasetInvalid("archive_expansion_limit")
        members = {item.filename: archive.read(item) for item in info}
    manifest = json.loads(members.pop("manifest.json"))
    if set(members) != set(manifest["members"]) or any(hashlib.sha256(data).hexdigest() != manifest["members"][name] for name, data in members.items()):
        raise DatasetInvalid("archive_member_hash_mismatch")
    environment = json.loads(members["environment.json"])
    if environment["image"] != pool.image or environment["source_hashes"] != pool.config.get("source_hashes") or environment["dependency_lock"] != pool.config.get("dependency_lock"):
        raise DatasetInvalid("exact_locked_replay_environment_required")
    plan = parse_plan(members["experiment-plan.json"].decode())
    with connection(principal) as db:
        for purpose in ("train", "export_raw", "export_model"):
            require_purpose(db, plan.dataset_ref.version_id, principal, purpose, plan.dataset_ref.governance_hash)
    total_cpu = 0.0
    started = time.monotonic()

    def stage(name, packet):
        nonlocal total_cpu
        if heartbeat() != "running":
            raise DatasetInvalid("replay_cancelled")
        if time.monotonic()-started > job["reserved_seconds"]+180:
            raise DatasetInvalid("replay_control_wall_limit")
        path = root / (job["id"] + "-replay-" + name + ".json")
        encoded = json.dumps(packet, ensure_ascii=False, allow_nan=False).encode()
        if len(encoded) > 20_000_000:
            raise DatasetInvalid("execution_input_limit")
        path.write_bytes(encoded)
        child = {**job, "input_ref": str(path), "input_hash": hashlib.sha256(encoded).hexdigest(), "reserved_seconds": plan.budget.wall_seconds}
        def bounded_heartbeat():
            return heartbeat() if time.monotonic()-started <= job["reserved_seconds"]+180 else "budget_exhausted"
        result = pool.execute(child, bounded_heartbeat, register)
        total_cpu += result["cpu_seconds"]
        if result.get("cancelled"):
            raise DatasetInvalid("replay_cancelled")
        return result

    originals = [{"suffix": "." + name.rsplit(".", 1)[-1], "sha256": hashlib.sha256(data).hexdigest(), "bytes": base64.b64encode(data).decode()}
                 for name, data in sorted(members.items()) if name.startswith("originals/")]
    cleaned = stage("clean", {"action": "clean", "cleaning_plan": json.loads(members["cleaning-plan.json"]), "originals": originals})["cleaned"]
    original_cleaned = json.loads(members["cleaned/dataset.json"])
    if cleaned != original_cleaned or cleaned["content_hash"] != plan.dataset_ref.logical_hash:
        raise DatasetInvalid("raw_replay_cleaned_v1_hash_mismatch")
    rows = cleaned["rows"]
    if isinstance(plan, ExperimentPlan):
        split = make_split(rows, plan)
        lookup = {row["__wb_row_id"]: row for row in rows}
        trained = stage("train", {"action": "train", "plan": plan.model_dump(mode="json"), "split": split,
                                  "train": [lookup[i] for i in split["parts"]["train"]], "validation": [lookup[i] for i in split["parts"]["validation"]]})
        tested = stage("test", {"action": "test", "plan": plan.model_dump(mode="json"), "test": [lookup[i] for i in split["parts"]["test"]],
                                **{key: trained[key] for key in ("frozen", "frozen_sha256", "freeze_hash")}})
        original_training = json.loads(members["results/train-" + manifest["job_id"] + ".json"])
        if trained["selected"] != original_training["selected"] or trained["model_hash"] != original_training["model_hash"]:
            raise DatasetInvalid("replay_frozen_model_mismatch")
        for name, contents in members.items():
            if name.startswith("results/test-"):
                original_test = json.loads(contents)["test"]
                for metric, value in original_test.items():
                    if isinstance(value, (int, float)) and not math.isclose(value, tested["test"][metric], rel_tol=1e-8, abs_tol=1e-8):
                        raise DatasetInvalid("replay_test_metric_mismatch")
        prediction_checks = []
        prefixes = sorted({name.split("/")[1] for name in members if name.startswith("prediction-inputs/")})
        if len(prefixes) > 3:
            raise DatasetInvalid("replay_prediction_version_limit")
        for index, version in enumerate(prefixes):
            prefix = "prediction-inputs/" + version + "/"
            reference = json.loads(members[prefix + "dataset-reference.json"])
            with connection(principal) as db:
                require_purpose(db, reference["version_id"], principal, "predict", reference["governance_hash"])
                require_purpose(db, reference["version_id"], principal, "export_raw", reference["governance_hash"])
            inputs = [{"suffix": "." + name.rsplit(".", 1)[-1], "sha256": hashlib.sha256(data).hexdigest(), "bytes": base64.b64encode(data).decode()} for name, data in sorted(members.items()) if name.startswith(prefix + "originals/")]
            next_cleaned = stage("prediction-clean-" + str(index), {"action": "clean", "cleaning_plan": json.loads(members[prefix + "cleaning-plan.json"]), "originals": inputs})["cleaned"]
            if next_cleaned != json.loads(members[prefix + "cleaned/dataset.json"]):
                raise DatasetInvalid("replay_prediction_cleaning_mismatch")
            predicted = stage("prediction-" + str(index), {"action": "predict", "plan": plan.model_dump(mode="json"), "rows": next_cleaned["rows"], "prediction_ref": reference,
                                                         "feature_dictionary": [(f.name, f.kind, f.unit) for f in plan.features], **{key: trained[key] for key in ("frozen", "frozen_sha256", "freeze_hash")}})
            originals = [json.loads(data) for name, data in members.items() if name.startswith("results/predict-") and json.loads(data).get("prediction_ref", {}).get("version_id") == version]
            if not originals or any(item["predictions"] != predicted["predictions"] for item in originals):
                raise DatasetInvalid("replay_prediction_output_mismatch")
            prediction_checks.append({"version_id": version, "sample_count": len(predicted["predictions"]), "status": "matched"})
        replay_result = {"selected": trained["selected"], "fits": trained["fits"], "test": tested["test"], "split_hash": split["hash"]}
        replay_result["prediction_checks"] = prediction_checks
    else:
        explored = stage("explore", {"action": "explore", "plan": plan.model_dump(mode="json"), "rows": rows})
        original = json.loads(members["results/explore-" + manifest["job_id"] + ".json"])
        if (explored["frozen_sha256"] != hashlib.sha256(members["model.bin"]).hexdigest()
                or explored["row_ids"] != original["row_ids"]
                or not equivalent(explored["exploration"], original["exploration"])):
            raise DatasetInvalid("replay_exploration_output_mismatch")
        replay_result = {"exploration": explored["exploration"], "fits": explored["fits"], "model_and_outputs": "matched"}
    return {"replay": {"status": "reproduced_from_originals", "logical_hash": cleaned["content_hash"], "image": pool.image, **replay_result}, "cpu_seconds": total_cpu}


def equivalent(actual, expected):
    """Compare complete unlabeled outputs, preserving labels and bounded float drift."""
    if isinstance(expected, dict):
        return isinstance(actual, dict) and actual.keys() == expected.keys() and all(equivalent(actual[k], v) for k, v in expected.items())
    if isinstance(expected, list):
        return isinstance(actual, list) and len(actual) == len(expected) and all(equivalent(a, b) for a, b in zip(actual, expected))
    if isinstance(expected, float):
        return type(actual) in {float, int} and math.isclose(actual, expected, rel_tol=1e-8, abs_tol=1e-8)
    return type(actual) is type(expected) and actual == expected
