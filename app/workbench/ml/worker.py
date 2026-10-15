"""Separate ML control worker. Fits happen only in the qualified local pool."""

import hashlib
import json
import os
import subprocess
import time
import uuid

from fastapi import HTTPException

from app.security import Principal
from app.store import connection, init
from app.workbench.data.lifecycle import register_job_files
from app.workbench.ml.admission import prediction_data
from app.workbench.ml.contracts import ExperimentPlan, parse_plan
from app.workbench.ml.jobs import claim, event, expire_leases, fenced, finish, heartbeat
from app.workbench.ml.repository import owned_plan, validate_reference
from app.workbench.ml.runtime import LocalPool, ReclamationError
from app.workbench.storage import safe_path


def recover(pool):
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        expire_leases(db)
        known = {row["id"]: dict(row) for row in db.execute("SELECT id,status,lease_until,fencing FROM wb_ml_jobs").fetchall()}
        abandoned = [dict(row) for row in db.execute("SELECT * FROM wb_ml_jobs WHERE status='lease_lost' AND container_id IS NOT NULL").fetchall()]
    pool.reconcile(known)
    for job in abandoned:
        pool.remove(job["container_id"], job["id"])
        register_job_files(job)
        with connection() as db:
            db.execute("UPDATE wb_ml_jobs SET container_id=NULL WHERE id=? AND status='lease_lost'", (job["id"],))
    with connection() as db:
        recovered = [dict(row) for row in db.execute("SELECT * FROM wb_ml_jobs WHERE status='lease_lost' AND container_id IS NULL AND error_code='lease_expired_runtime_reclaim_pending'").fetchall()]
    for job in recovered:
        register_job_files(job)
        with connection() as db:
            db.execute("UPDATE wb_ml_jobs SET error_code='lease_expired_runtime_reclaimed' WHERE id=? AND status='lease_lost' AND container_id IS NULL", (job["id"],))
    with connection() as db:
        terminal = [dict(row) for row in db.execute("SELECT j.* FROM wb_ml_jobs j WHERE j.status IN ('cancelled','failed') AND j.container_id IS NULL AND NOT EXISTS(SELECT 1 FROM wb_retention_files f WHERE f.job_id=j.id AND f.kind='ml_input') LIMIT 20").fetchall()]
    for job in terminal:
        register_job_files(job)


def tick(pool, worker_id):
    recover(pool)
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT id FROM wb_ml_jobs WHERE status IN ('running','cancel_requested') LIMIT 1").fetchone():
            return False
        job = claim(db, worker_id, lease_seconds=120)
    if not job:
        return False
    principal = Principal(job["tenant"], job["owner"])

    def verify_prediction():
        if job["phase"] != "predict":
            return
        raw = safe_path(job["input_ref"]).read_bytes()
        if hashlib.sha256(raw).hexdigest() != job["input_hash"]:
            raise ValueError("execution_input_hash_changed")
        packet = json.loads(raw)
        reference = packet["prediction_ref"]
        _, current = prediction_data(ExperimentPlan.model_validate(packet["plan"]), reference["version_id"], principal, reference["governance_hash"])
        if current != reference:
            raise ValueError("prediction_source_changed")

    def beat():
        verify_prediction()
        with connection(principal) as db:
            db.execute("BEGIN IMMEDIATE")
            current = fenced(db, job["id"], worker_id, job["fencing"], allow_cancel=True)
            if current["status"] == "cancel_requested":
                return heartbeat(db, job["id"], worker_id, job["fencing"], lease_seconds=120)
            plan_row = owned_plan(db, job["plan_id"], principal)
            if plan_row["confirmed_hash"] != job["plan_hash"]:
                raise ValueError("confirmed_plan_changed")
            validate_reference(db, parse_plan(plan_row["payload"]), principal)
            return heartbeat(db, job["id"], worker_id, job["fencing"], lease_seconds=120)

    def register(container):
        with connection(principal) as db:
            db.execute("BEGIN IMMEDIATE")
            fenced(db, job["id"], worker_id, job["fencing"])
            db.execute("UPDATE wb_ml_jobs SET container_id=? WHERE id=?", (container, job["id"]))

    try:
        beat()
        if job["phase"] == "replay":
            from app.workbench.ml.replay import execute
            result = execute(job, pool, beat, register)
        elif job["phase"] == "archive":
            from app.workbench.ml.archive import build
            result = build(job, pool)
        else:
            result = pool.execute(job, beat, register)
            result["runtime"] = {"image": pool.image, "source_hashes": pool.config.get("source_hashes", {}), "dependency_lock": pool.config.get("dependency_lock", {}), "production_enabled": False}
        if job["phase"] == "predict" and not result.get("cancelled"):
            result["prediction_ref"] = json.loads(safe_path(job["input_ref"]).read_bytes())["prediction_ref"]
        register_job_files(job)
        with connection(principal) as db:
            db.execute("BEGIN IMMEDIATE")
            finish(db, job["id"], worker_id, job["fencing"], result["cpu_seconds"], result,
                   cancelled=result.get("cancelled", False), runtime_reclaimed=True)
            db.execute("UPDATE wb_ml_jobs SET container_id=NULL WHERE id=?", (job["id"],))
    except ReclamationError as error:
        # Keep the reservation and container identity until recovery proves removal.
        with connection(principal) as db:
            owned_plan(db, job["plan_id"], principal)
            # This controller has relinquished execution; fence it immediately.
            # Unknown outcomes remain fully charged and are never auto-refitted.
            db.execute("UPDATE wb_ml_jobs SET error_code=?,lease_until=? WHERE id=? AND fencing=? AND lease_owner=?",
                       (str(error), time.time(), job["id"], job["fencing"], worker_id))
            event(db, job, "runtime_reclamation_pending", {"code": str(error)})
        return True
    except (ValueError, OSError, HTTPException, subprocess.SubprocessError) as error:
        register_job_files(job)
        with connection(principal) as db:
            db.execute("BEGIN IMMEDIATE")
            current = db.execute("SELECT * FROM wb_ml_jobs WHERE id=?", (job["id"],)).fetchone()
            # If the lease expired, recovery fences and reclaims it on the next tick.
            if current["lease_until"] and current["lease_until"] > time.time():
                finish(db, job["id"], worker_id, job["fencing"], job["reserved_seconds"],
                       error_code=getattr(error, "code", "ml_execution_failed"), runtime_reclaimed=True)
                db.execute("UPDATE wb_ml_jobs SET container_id=NULL WHERE id=?", (job["id"],))
    finally:
        # A one-shot controller must not leave expired leases looking live until
        # another unrelated job happens to trigger the next polling iteration.
        recover(pool)
    return True


def main():
    if os.getenv("APP_ENV") == "production":
        raise ValueError("production_ml_pool_disabled")
    if os.getenv("AGENT_WORKER_DATABASE_URL"):
        os.environ["AGENT_DATABASE_URL"] = os.environ["AGENT_WORKER_DATABASE_URL"]
    pool = LocalPool.from_environment()
    init()
    worker_id = str(uuid.uuid4())
    while True:
        try:
            if not tick(pool, worker_id):
                time.sleep(1)
        except (ValueError, OSError, subprocess.SubprocessError):
            time.sleep(5)


if __name__ == "__main__":
    main()
