"""Signed, owner-bound experiment control API. No sklearn import or fit here."""

import hashlib
import json
import os
import subprocess
import time
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.responses import FileResponse
from pydantic import Field

from app.providers import routing_snapshot
from app.security import auth
from app.store import connection
from app.workbench.data.datasets import DatasetInvalid, snapshot_metadata, version_detail, visible_version
from app.workbench.data.governance import require_purpose as _require_purpose
from app.workbench.ml.admission import admitted_data, prediction_data
from app.workbench.ml.contracts import ExperimentPlan, ExplorationPlan, Strict, digest, parse_plan
from app.workbench.ml.jobs import enqueue, owned_job, request_cancel
from app.workbench.ml.repository import confirm_plan, create_plan, owned_plan, revise_plan
from app.workbench.storage import directory


def schema_ready(principal=Depends(auth)):
    try:
        with connection(principal) as db:
            row = db.execute("SELECT version FROM wb_ml_schema_meta WHERE id=1").fetchone()
            if not row or row[0] != 3:
                raise ValueError("ml_migration_required")
            db.execute("SELECT kind,parent_job_id,governance_hash FROM wb_ml_proposals LIMIT 0")
            db.execute("SELECT disk_reserved_bytes FROM wb_ml_jobs LIMIT 0")
            db.execute("SELECT job_id FROM wb_ml_job_sources LIMIT 0")
    except Exception:
        raise HTTPException(503, "ml_migration_required") from None


router = APIRouter(prefix="/api/workbench/experiments", dependencies=[Depends(schema_ready)])


class PlanRequest(Strict):
    plan: ExperimentPlan | ExplorationPlan


class RevisionRequest(PlanRequest):
    expected_revision: int = Field(ge=1)


class ConfirmRequest(Strict):
    expected_revision: int = Field(ge=1)
    plan_hash: str = Field(pattern="^[a-f0-9]{64}$")


class TrainRequest(Strict):
    plan_id: str
    plan_hash: str = Field(pattern="^[a-f0-9]{64}$")


class FinalizeRequest(Strict):
    freeze_hash: str = Field(pattern="^[a-f0-9]{64}$")


class PredictRequest(FinalizeRequest):
    # HTTP JSON carries UUIDs as strings; retain strict validation elsewhere.
    version_id: uuid.UUID = Field(strict=False)


class ArchiveRequest(Strict):
    mode: Literal["complete", "reference"]


class ProposalRequest(Strict):
    version_id: uuid.UUID = Field(strict=False)
    goal: str = Field(min_length=1, max_length=2000)


@router.post("/jobs/{identifier}/report")
def request_report(identifier: uuid.UUID, principal=Depends(auth), key: str | None = Header(default=None, alias="Idempotency-Key")):
    if os.getenv("AGENT_MODE") != "live":
        raise HTTPException(503, "live_team_model_mode_required")
    routing = routing_snapshot()
    with connection(principal) as db:
        db.execute("BEGIN IMMEDIATE")
        job = owned_job(db, str(identifier), principal)
        plan = parse_plan(owned_plan(db, job["plan_id"], principal)["payload"])
        if job["status"] != "completed" or not job["result"]:
            raise HTTPException(409, "completed_result_required")
        require_purpose(db, plan.dataset_ref.version_id, principal, "llm_profile", plan.dataset_ref.governance_hash)
        identity = digest({"mode": "report", "job_id": job["id"], "result_hash": digest(json.loads(job["result"]))})
        existing = db.execute("SELECT * FROM wb_ml_proposals WHERE tenant=? AND request_key=?", (principal.tenant, key_value(key))).fetchone()
        if existing:
            if existing["owner"] != principal.actor or existing["request_hash"] != identity:
                raise HTTPException(409, "report_idempotency_conflict")
            return {"id": existing["id"], "status": existing["status"]}
        report_id = str(uuid.uuid4())
        db.execute("INSERT INTO wb_ml_proposals(id,version_id,tenant,owner,request_key,request_hash,goal,status,routing,created_at,kind,parent_job_id,governance_hash) VALUES(?,?,?,?,?,?,?,'queued',?,?,'report',?,?)",
                   (report_id, plan.dataset_ref.version_id, principal.tenant, principal.actor, key, identity, "Explain real experiment result", json.dumps(routing), time.time(), job["id"], plan.dataset_ref.governance_hash))
    return {"id": report_id, "status": "queued"}


@router.post("/proposals")
def request_proposal(body: ProposalRequest, principal=Depends(auth), key: str | None = Header(default=None, alias="Idempotency-Key")):
    if os.getenv("AGENT_MODE") != "live":
        raise HTTPException(503, "live_team_model_mode_required")
    routing = routing_snapshot()
    identity = digest({"version_id": str(body.version_id), "goal": body.goal})
    with connection(principal) as db:
        db.execute("BEGIN IMMEDIATE")
        row = visible_version(db, str(body.version_id), principal)
        if row["owner"] != principal.actor:
            raise HTTPException(403, "proposal_dataset_owner_required")
        require_purpose(db, str(body.version_id), principal, "llm_profile")
        governance_hash = db.execute("SELECT payload_hash FROM wb_data_governance_revisions WHERE version_id=? ORDER BY revision DESC LIMIT 1", (str(body.version_id),)).fetchone()[0]
        existing = db.execute("SELECT * FROM wb_ml_proposals WHERE tenant=? AND request_key=?", (principal.tenant, key_value(key))).fetchone()
        if existing:
            if existing["owner"] != principal.actor or existing["request_hash"] != identity:
                raise HTTPException(409, "proposal_idempotency_conflict")
            return {"id": existing["id"], "status": existing["status"]}
        identifier = str(uuid.uuid4())
        db.execute("INSERT INTO wb_ml_proposals(id,version_id,tenant,owner,request_key,request_hash,goal,status,routing,created_at,governance_hash) "
                   "VALUES(?,?,?,?,?,?,?,'queued',?,?,?)", (identifier, str(body.version_id), principal.tenant, principal.actor, key, identity, body.goal, json.dumps(routing), time.time(), governance_hash))
    return {"id": identifier, "status": "queued"}


@router.get("/proposals/{identifier}")
def proposal_detail(identifier: uuid.UUID, principal=Depends(auth)):
    with connection(principal) as db:
        row = db.execute("SELECT * FROM wb_ml_proposals WHERE id=? AND tenant=? AND owner=?", (str(identifier), principal.tenant, principal.actor)).fetchone()
        if not row:
            raise HTTPException(404, "proposal_not_visible")
        if not row["governance_hash"]:
            raise HTTPException(409, "proposal_governance_reference_required")
        require_purpose(db, row["version_id"], principal, "view", row["governance_hash"])
        return {"id": row["id"], "status": row["status"], "error_code": row["error_code"],
                "result": json.loads(row["result"]) if row["result"] else None,
                "events": [dict(e) for e in db.execute("SELECT stage,detail,created FROM events WHERE run_id=? ORDER BY id", (str(identifier),)).fetchall()]}


@router.get("/proposals/{identifier}/reports/{name}")
def download_report(identifier: uuid.UUID, name: Literal["workbook.xlsx", "document.docx", "presentation.pptx", "report.md"], principal=Depends(auth)):
    from app.workbench.storage import safe_path
    with connection(principal) as db:
        row = db.execute("SELECT * FROM wb_ml_proposals WHERE id=? AND tenant=? AND owner=?", (str(identifier), principal.tenant, principal.actor)).fetchone()
        if not row or row["kind"] != "report" or row["status"] != "ready" or not row["result"]:
            raise HTTPException(404, "reviewed_report_not_visible")
        require_purpose(db, row["version_id"], principal, "view")
        for source in db.execute("SELECT version_id,governance_hash FROM wb_ml_job_sources WHERE job_id=?", (row["parent_job_id"],)).fetchall():
            require_purpose(db, source["version_id"], principal, "view", source["governance_hash"])
        files = json.loads(row["result"])["office"]["files"]
    registered = next((file for file in files if file["name"] == name), None)
    path = safe_path(directory(str(identifier)) / name)
    if not registered or path.stat().st_size != registered["size"] or hashlib.sha256(path.read_bytes()).hexdigest() != registered["sha256"]:
        raise HTTPException(422, "report_artifact_hash_mismatch")
    return FileResponse(path, filename=name)


def invalid(error):
    code = error.code if isinstance(error, DatasetInvalid) else "experiment_input_invalid"
    status = 410 if code in {"retention_expired", "dataset_retired"} else 403 if code == "usage_not_authorized" else 429 if code in {"cpu_budget_exceeded", "ml_storage_budget_exceeded"} else 409 if "conflict" in code or code == "governance_changed" else 422
    return HTTPException(status, code)


def require_purpose(*args, **kwargs):
    try:
        return _require_purpose(*args, **kwargs)
    except DatasetInvalid as error:
        raise invalid(error) from None


def pool_available():
    if os.getenv("APP_ENV") == "production":
        return False
    from app.workbench.ml.runtime import LocalPool

    try:
        LocalPool.from_environment().docker("info", "--format", "{{.ServerVersion}}", timeout=10)
        return True
    except (ValueError, OSError, subprocess.SubprocessError):
        return False


def packet_file(packet):
    encoded = json.dumps(packet, ensure_ascii=False, allow_nan=False).encode()
    if len(encoded) > 20_000_000:
        raise DatasetInvalid("execution_input_limit")
    path = directory(str(uuid.uuid4())) / "packet.json"
    with path.open("xb") as stream:
        stream.write(encoded)
    return str(path), hashlib.sha256(encoded).hexdigest()


def enqueue_packet(principal, plan_id, plan_hash, key, split_hash, packet, phase="train", additional_refs=()):
    """Remove this request's unused packet on rejection or idempotent replay."""
    from app.workbench.data.lifecycle import delete_registered
    from app.workbench.ml.registry import require_registry_pool, requires_extension
    from app.workbench.storage import safe_path

    if phase in {'train', 'test', 'predict', 'explore', 'replay'}:
        with connection(principal) as db:
            checked_plan = parse_plan(owned_plan(db, plan_id, principal)['payload'])
        if requires_extension(checked_plan):
            from app.workbench.ml.runtime import LocalPool
            require_registry_pool(checked_plan, LocalPool.from_environment().config)

    ref, checksum = packet_file(packet)
    job = None
    committed = False
    try:
        with connection(principal) as db:
            db.execute("BEGIN IMMEDIATE")
            job = enqueue(db, principal, plan_id, plan_hash, key, split_hash, ref, checksum,
                          int(os.getenv("ML_MONTHLY_CPU_SECONDS", "3600")), phase=phase)
            for reference in additional_refs:
                purpose = "export_raw" if phase == "archive" and packet["archive_mode"] == "complete" else "view" if phase in {"archive", "replay"} else "predict"
                require_purpose(db, reference["version_id"], principal, purpose, reference["governance_hash"])
                db.execute("INSERT INTO wb_ml_job_sources(job_id,version_id,tenant,owner,governance_hash) VALUES(?,?,?,?,?) ON CONFLICT(job_id,version_id) DO NOTHING", (job["id"], reference["version_id"], principal.tenant, principal.actor, reference["governance_hash"]))
        committed = True
        return job
    finally:
        if not committed or job is None or job["input_ref"] != ref:
            delete_registered({"path": ref, "sha256": checksum, "size": safe_path(ref).stat().st_size})


def key_value(key):
    if not key or not 8 <= len(key) <= 100 or any(not (c.isascii() and (c.isalnum() or c in "_-")) for c in key):
        raise HTTPException(422, "idempotency_key_required")
    return key


def public_job(row):
    keys = ("id", "plan_id", "status", "phase", "plan_hash", "split_hash", "fencing", "attempt",
            "reserved_seconds", "charged_seconds", "error_code", "created_at", "updated_at")
    result = {key: row[key] for key in keys}
    if row["result"]:
        result["result"] = {k: v for k, v in json.loads(row["result"]).items() if k not in {"frozen", "frozen_sha256"}}
    return result


def visible_result(db, row, principal):
    result = public_job(row)
    try:
        parent = owned_plan(db, row["plan_id"], principal)
        plan = parse_plan(parent["payload"])
        if parent["plan_hash"] != row["plan_hash"]:
            raise DatasetInvalid("plan_changed")
        require_purpose(db, plan.dataset_ref.version_id, principal, "view", plan.dataset_ref.governance_hash)
        for source in db.execute("SELECT version_id,governance_hash FROM wb_ml_job_sources WHERE job_id=?", (row["id"],)).fetchall():
            require_purpose(db, source["version_id"], principal, "view", source["governance_hash"])
        reference = result.get("result", {}).get("prediction_ref")
        if reference:
            require_purpose(db, reference["version_id"], principal, "view", reference["governance_hash"])
    except (ValueError, HTTPException):
        result.pop("result", None)
        result["data_status"] = "unavailable"
    return result


@router.get("/capabilities")
def capabilities(principal=Depends(auth)):
    from app.workbench.ml.registry import REGISTRY_VERSION, catalog, pool_matches_registry
    extended = False
    available = pool_available()
    if available:
        from app.workbench.ml.runtime import LocalPool
        try:
            extended = pool_matches_registry(LocalPool.from_environment().config)
        except (ValueError, OSError, KeyError):
            extended = False
    return {"local_training": available, "production_training": False, "planning": "manual_review_or_team_model",
            "resource_profile": "local-cpu-development-v1", "algorithm_registry": REGISTRY_VERSION,
            "algorithms": catalog(), "extended_algorithms_ready": extended}


@router.get("/datasets/{identifier}")
def dataset_metadata(identifier: uuid.UUID, principal=Depends(auth)):
    with connection(principal) as db:
        row = visible_version(db, str(identifier), principal)
        metadata = snapshot_metadata(db, row)
        dictionary = require_purpose(db, str(identifier), principal, "train")
        governance = db.execute("SELECT payload_hash FROM wb_data_governance_revisions WHERE version_id=? ORDER BY revision DESC LIMIT 1",
                                (str(identifier),)).fetchone()
    detail = version_detail(row, metadata)
    if detail["verification"] != "verified":
        raise HTTPException(422, "verified_dataset_required")
    return {"dataset_ref": {**detail["dataset_ref"], "governance_hash": governance["payload_hash"]},
            "dictionary": dictionary.model_dump(mode="json"), "profile": detail["profile"], "local_training": pool_available()}


@router.post("/plans")
def save_plan(body: PlanRequest, principal=Depends(auth), key: str | None = Header(default=None, alias="Idempotency-Key")):
    try:
        if not body.plan.questions:
            admitted_data(body.plan, principal)
        with connection(principal) as db:
            db.execute("BEGIN IMMEDIATE")
            return create_plan(db, body.plan, principal, key_value(key))
    except ValueError as error:
        raise invalid(error) from None


@router.get("/plans/{identifier}")
def get_plan(identifier: uuid.UUID, principal=Depends(auth)):
    with connection(principal) as db:
        row = owned_plan(db, str(identifier), principal)
        plan = parse_plan(row["payload"])
        require_purpose(db, plan.dataset_ref.version_id, principal, "view", plan.dataset_ref.governance_hash)
        return row


@router.post("/plans/{identifier}/revise")
def revise(identifier: uuid.UUID, body: RevisionRequest, principal=Depends(auth)):
    try:
        if not body.plan.questions:
            admitted_data(body.plan, principal)
        with connection(principal) as db:
            db.execute("BEGIN IMMEDIATE")
            return revise_plan(db, str(identifier), principal, body.plan, body.expected_revision)
    except ValueError as error:
        raise invalid(error) from None


@router.post("/plans/{identifier}/confirm")
def confirm(identifier: uuid.UUID, body: ConfirmRequest, principal=Depends(auth)):
    try:
        with connection(principal) as db:
            row = owned_plan(db, str(identifier), principal)
        plan = parse_plan(row["payload"])
        _, split = admitted_data(plan, principal)
        with connection(principal) as db:
            db.execute("BEGIN IMMEDIATE")
            saved = confirm_plan(db, str(identifier), principal, body.expected_revision, body.plan_hash)
        return {**saved, "admission": {"split_hash": split["hash"], "counts": {k: len(v) for k, v in split["parts"].items()}}}
    except ValueError as error:
        raise invalid(error) from None


@router.post("/jobs")
def start(body: TrainRequest, principal=Depends(auth), key: str | None = Header(default=None, alias="Idempotency-Key")):
    if not pool_available():
        raise HTTPException(503, "qualified_local_cpu_pool_required")
    try:
        with connection(principal) as db:
            row = owned_plan(db, body.plan_id, principal)
        plan = parse_plan(row["payload"])
        if plan.budget.memory_mb > 1024 or plan.budget.memory_mb < 512:
            raise DatasetInvalid("local_pool_memory_profile_requires_512_to_1024mb")
        rows, split = admitted_data(plan, principal)
        lookup = {row["__wb_row_id"]: row for row in rows}
        phase = "explore" if isinstance(plan, ExplorationPlan) else "train"
        packet = {"action": phase, "plan": plan.model_dump(mode="json"), "split": split}
        if phase == "explore":
            packet["rows"] = rows
        else:
            packet.update(train=[lookup[i] for i in split["parts"]["train"]], validation=[lookup[i] for i in split["parts"]["validation"]])
        job = enqueue_packet(principal, body.plan_id, body.plan_hash, key_value(key), split["hash"], packet, phase=phase)
        return public_job(job)
    except ValueError as error:
        raise invalid(error) from None


@router.get("/jobs")
def list_jobs(principal=Depends(auth)):
    with connection(principal) as db:
        return [visible_result(db, dict(row), principal) for row in db.execute("SELECT * FROM wb_ml_jobs WHERE tenant=? AND owner=? ORDER BY created_at DESC LIMIT 30",
                                                           (principal.tenant, principal.actor)).fetchall()]


@router.get("/jobs/{identifier}")
def job_detail(identifier: uuid.UUID, principal=Depends(auth)):
    with connection(principal) as db:
        job = owned_job(db, str(identifier), principal)
        plan = parse_plan(owned_plan(db, job["plan_id"], principal)["payload"])
        require_purpose(db, plan.dataset_ref.version_id, principal, "view", plan.dataset_ref.governance_hash)
        result = visible_result(db, job, principal)
        result["events"] = [dict(e) for e in db.execute("SELECT fencing,kind,detail,created_at FROM wb_ml_job_events WHERE job_id=? ORDER BY created_at,id", (str(identifier),)).fetchall()]
        return result


@router.post("/jobs/{identifier}/cancel")
def cancel(identifier: uuid.UUID, principal=Depends(auth)):
    with connection(principal) as db:
        db.execute("BEGIN IMMEDIATE")
        return visible_result(db, request_cancel(db, str(identifier), principal), principal)


@router.post("/jobs/{identifier}/finalize")
def finalize(identifier: uuid.UUID, body: FinalizeRequest, principal=Depends(auth), key: str | None = Header(default=None, alias="Idempotency-Key")):
    if not pool_available():
        raise HTTPException(503, "qualified_local_cpu_pool_required")
    try:
        with connection(principal) as db:
            parent = owned_job(db, str(identifier), principal)
            row = owned_plan(db, parent["plan_id"], principal)
        if parent["status"] != "completed" or parent["phase"] != "train":
            raise DatasetInvalid("completed_training_required")
        frozen = json.loads(parent["result"])
        if frozen["freeze_hash"] != body.freeze_hash:
            raise DatasetInvalid("freeze_hash_mismatch")
        plan = parse_plan(row["payload"])
        rows, split = admitted_data(plan, principal)
        if split["hash"] != parent["split_hash"]:
            raise DatasetInvalid("frozen_split_changed")
        lookup = {row["__wb_row_id"]: row for row in rows}
        packet = {"action": "test", "plan": plan.model_dump(mode="json"), "test": [lookup[i] for i in split["parts"]["test"]],
                  "frozen": frozen["frozen"], "frozen_sha256": frozen["frozen_sha256"], "freeze_hash": body.freeze_hash}
        # A stable server-owned key prevents repeated finalize under different client keys.
        key_value(key)
        child = enqueue_packet(principal, parent["plan_id"], parent["plan_hash"], "finalize_" + parent["id"], split["hash"], packet, phase="test")
        return public_job(child)
    except ValueError as error:
        raise invalid(error) from None


@router.post("/jobs/{identifier}/predict")
def batch_predict(identifier: uuid.UUID, body: PredictRequest, principal=Depends(auth), key: str | None = Header(default=None, alias="Idempotency-Key")):
    if not pool_available():
        raise HTTPException(503, "qualified_local_cpu_pool_required")
    try:
        with connection(principal) as db:
            parent = owned_job(db, str(identifier), principal)
            row = owned_plan(db, parent["plan_id"], principal)
            plan = parse_plan(row["payload"])
            require_purpose(db, plan.dataset_ref.version_id, principal, "predict", plan.dataset_ref.governance_hash)
        if parent["status"] != "completed" or parent["phase"] != "train":
            raise DatasetInvalid("completed_training_required")
        frozen = json.loads(parent["result"])
        if frozen["freeze_hash"] != body.freeze_hash:
            raise DatasetInvalid("freeze_hash_mismatch")
        rows, reference = prediction_data(plan, str(body.version_id), principal)
        packet = {"action": "predict", "plan": plan.model_dump(mode="json"), "rows": rows,
                  "prediction_ref": reference, "feature_dictionary": [(f.name, f.kind, f.unit) for f in plan.features],
                  **{k: frozen[k] for k in ("frozen", "frozen_sha256", "freeze_hash")}}
        child = enqueue_packet(principal, parent["plan_id"], parent["plan_hash"], key_value(key), digest(reference), packet, phase="predict", additional_refs=(reference,))
        return public_job(child)
    except ValueError as error:
        raise invalid(error) from None


@router.post("/jobs/{identifier}/archive")
def request_archive(identifier: uuid.UUID, body: ArchiveRequest, principal=Depends(auth), key: str | None = Header(default=None, alias="Idempotency-Key")):
    try:
        with connection(principal) as db:
            parent = owned_job(db, str(identifier), principal)
            plan = parse_plan(owned_plan(db, parent["plan_id"], principal)["payload"])
            if parent["status"] != "completed" or parent["phase"] not in {"train", "explore"}:
                raise DatasetInvalid("completed_model_required")
            require_purpose(db, plan.dataset_ref.version_id, principal, "export_model", plan.dataset_ref.governance_hash)
            if body.mode == "complete":
                require_purpose(db, plan.dataset_ref.version_id, principal, "export_raw", plan.dataset_ref.governance_hash)
            related = db.execute("SELECT result FROM wb_ml_jobs WHERE plan_id=? AND plan_hash=? AND status='completed' AND phase='predict' AND result IS NOT NULL", (parent["plan_id"], parent["plan_hash"])).fetchall()
            references = [json.loads(row["result"])["prediction_ref"] for row in related]
        packet = {"archive_mode": body.mode, "parent_job_id": parent["id"]}
        return public_job(enqueue_packet(principal, parent["plan_id"], parent["plan_hash"], key_value(key), parent["split_hash"], packet, phase="archive", additional_refs=references))
    except ValueError as error:
        raise invalid(error) from None


@router.get("/jobs/{identifier}/archive")
def download_archive(identifier: uuid.UUID, principal=Depends(auth)):
    from app.workbench.storage import safe_path
    try:
        with connection(principal) as db:
            job = owned_job(db, str(identifier), principal)
            plan = parse_plan(owned_plan(db, job["plan_id"], principal)["payload"])
            if job["status"] != "completed" or job["phase"] != "archive" or not job["result"]:
                raise DatasetInvalid("completed_archive_required")
            require_purpose(db, plan.dataset_ref.version_id, principal, "export_model", plan.dataset_ref.governance_hash)
            output = json.loads(job["result"])["archive"]
            if output["mode"] == "complete":
                require_purpose(db, plan.dataset_ref.version_id, principal, "export_raw", plan.dataset_ref.governance_hash)
            for source in db.execute("SELECT version_id,governance_hash FROM wb_ml_job_sources WHERE job_id=?", (job["id"],)).fetchall():
                require_purpose(db, source["version_id"], principal, "export_raw" if output["mode"] == "complete" else "view", source["governance_hash"])
        path = safe_path(job["input_ref"]).parent / (job["id"] + ".zip")
        if path.stat().st_size != output["size"] or hashlib.sha256(path.read_bytes()).hexdigest() != output["sha256"]:
            raise DatasetInvalid("archive_hash_mismatch")
        return FileResponse(path, media_type="application/zip", filename="experiment-" + job["id"] + ".zip")
    except ValueError as error:
        raise invalid(error) from None


@router.post("/jobs/{identifier}/replay")
def request_replay(identifier: uuid.UUID, principal=Depends(auth), key: str | None = Header(default=None, alias="Idempotency-Key")):
    try:
        with connection(principal) as db:
            parent = owned_job(db, str(identifier), principal)
            if parent["phase"] != "archive" or parent["status"] != "completed" or not parent["result"]:
                raise DatasetInvalid("completed_archive_required")
            archive = json.loads(parent["result"])["archive"]
            if archive["mode"] != "complete" or archive["missing_inputs"]:
                raise DatasetInvalid("reference_archive_missing_inputs")
            references = [dict(row) for row in db.execute("SELECT version_id,governance_hash FROM wb_ml_job_sources WHERE job_id=?", (parent["id"],)).fetchall()]
        return public_job(enqueue_packet(principal, parent["plan_id"], parent["plan_hash"], key_value(key), parent["split_hash"], {"archive_job_id": parent["id"]}, phase="replay", additional_refs=references))
    except ValueError as error:
        raise invalid(error) from None
