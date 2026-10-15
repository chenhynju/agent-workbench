"""Serialized short transactions for CPU reservations and fenced durable jobs.

No fit, subprocess or filesystem access here. Runtime termination must precede
cancel settlement. Expired leases are fenced and conservatively charged.
"""

import json
import math
import os
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone

from app.db import PostgresDB
from app.workbench.data.datasets import DatasetInvalid
from app.workbench.ml.contracts import digest, parse_plan
from app.workbench.ml.repository import owned_plan, validate_reference


def owned_job(db, identifier, principal):
    row = db.execute("SELECT * FROM wb_ml_jobs WHERE id=? AND tenant=? AND owner=?",
                     (identifier, principal.tenant, principal.actor)).fetchone()
    if not row:
        raise DatasetInvalid("job_not_visible")
    return dict(row)


def event(db, job, kind, detail=None, now=None):
    db.execute("INSERT INTO wb_ml_job_events(id,job_id,tenant,owner,fencing,kind,detail,created_at) VALUES(?,?,?,?,?,?,?,?)",
               (str(uuid.uuid4()), job["id"], job["tenant"], job["owner"], job["fencing"], kind,
                json.dumps(detail or {}), time.time() if now is None else now))


@contextmanager
def tenant_accounting(db, principal):
    """Read only tenant aggregate counters, never another actor's records."""
    if not isinstance(db, PostgresDB):
        yield
        return
    context = db.execute("SELECT current_setting('app.tenant',true) AS tenant,current_setting('app.visibility',true) AS visibility").fetchone()
    if context['tenant'] != principal.tenant:
        raise DatasetInvalid('budget_tenant_context_mismatch')
    db.execute("SELECT set_config('app.visibility','all',true)")
    try:
        yield
    finally:
        db.execute("SELECT set_config('app.visibility',?,true)", (context['visibility'] or '',))


def enqueue(db, principal, plan_id, expected_hash, request_key, split_hash, input_ref, input_hash,
            quota_seconds, phase="train", now=None):
    """Caller verifies/publishes immutable input bundle before BEGIN IMMEDIATE."""
    if phase not in {"train", "test", "predict", "explore", "archive", "replay"} or not request_key or len(request_key) > 100:
        raise DatasetInvalid("invalid_job_request")
    moment = time.time() if now is None else now
    plan_row = owned_plan(db, plan_id, principal)
    if plan_row["status"] != "confirmed" or plan_row["confirmed_hash"] != expected_hash or plan_row["expires_at"] <= moment:
        raise DatasetInvalid("confirmed_plan_required")
    plan = parse_plan(plan_row["payload"])
    if plan.confirmable() != expected_hash:
        raise DatasetInvalid("plan_hash_mismatch")
    validate_reference(db, plan, principal)
    identity = digest({"plan_id": plan_id, "plan_hash": expected_hash, "phase": phase,
                       "split_hash": split_hash, "input_hash": input_hash})
    existing = db.execute("SELECT * FROM wb_ml_jobs WHERE tenant=? AND request_key=?",
                          (principal.tenant, request_key)).fetchone()
    if existing:
        if existing["owner"] != principal.actor or existing["request_hash"] != identity:
            raise DatasetInvalid("job_idempotency_conflict")
        return dict(existing)
    if not isinstance(quota_seconds, int) or quota_seconds < 1:
        raise DatasetInvalid("cpu_quota_unavailable")
    period = datetime.fromtimestamp(moment, timezone.utc).strftime("%Y-%m")
    with tenant_accounting(db, principal):
        used = db.execute("SELECT COALESCE(SUM(CASE WHEN status='held' THEN reserved_seconds ELSE charged_seconds END),0) AS used "
                          "FROM wb_ml_cpu_ledger WHERE tenant=? AND period=?", (principal.tenant, period)).fetchone()["used"]
        registered = db.execute("SELECT COALESCE(SUM(size),0) AS total FROM wb_retention_files WHERE tenant=? AND status='registered' AND kind IN ('ml_input','ml_output','ml_log','archive','prediction','report')", (principal.tenant,)).fetchone()["total"]
        pending = db.execute("SELECT COALESCE(SUM(j.disk_reserved_bytes),0) AS total FROM wb_ml_jobs j WHERE j.tenant=? AND (j.status IN ('queued','running','cancel_requested') OR (j.status='lease_lost' AND j.error_code='lease_expired_runtime_reclaim_pending') OR NOT EXISTS(SELECT 1 FROM wb_retention_files f WHERE f.job_id=j.id AND f.kind='ml_input'))", (principal.tenant,)).fetchone()["total"]
    reserved = min(900, plan.budget.wall_seconds * 7) if phase == "replay" else plan.budget.wall_seconds
    if used + reserved > quota_seconds:
        raise DatasetInvalid("cpu_budget_exceeded")
    disk_reserved = 256_000_000 if phase == "replay" else 64_000_000
    quota = int(os.getenv("ML_STORAGE_BYTES", "512000000"))
    if quota < 64_000_000 or registered + pending + disk_reserved > quota:
        raise DatasetInvalid("ml_storage_budget_exceeded")
    identifier = str(uuid.uuid4())
    db.execute("INSERT INTO wb_ml_jobs(id,plan_id,tenant,owner,request_key,request_hash,status,phase,plan_hash,split_hash,"
               "input_ref,input_hash,reserved_seconds,created_at,updated_at) VALUES(?,?,?,?,?,?,'queued',?,?,?,?,?,?,?,?)",
               (identifier, plan_id, principal.tenant, principal.actor, request_key, identity, phase, expected_hash,
                split_hash, input_ref, input_hash, reserved, moment, moment))
    db.execute("INSERT INTO wb_ml_job_sources(job_id,version_id,tenant,owner,governance_hash) VALUES(?,?,?,?,?)", (identifier, plan.dataset_ref.version_id, principal.tenant, principal.actor, plan.dataset_ref.governance_hash))
    db.execute("UPDATE wb_ml_jobs SET disk_reserved_bytes=? WHERE id=?", (disk_reserved, identifier))
    db.execute("INSERT INTO wb_ml_cpu_ledger(job_id,tenant,owner,period,reserved_seconds,status,created_at) VALUES(?,?,?,?,?,'held',?)",
               (identifier, principal.tenant, principal.actor, period, reserved, moment))
    job = owned_job(db, identifier, principal)
    event(db, job, "cpu_reserved", {"seconds": reserved, "phase": phase}, moment)
    return job


def claim(db, worker_id, lease_seconds=30, now=None):
    if not worker_id or not 5 <= lease_seconds <= 120:
        raise ValueError("invalid_ml_lease")
    moment = time.time() if now is None else now
    row = db.execute("SELECT * FROM wb_ml_jobs WHERE status='queued' ORDER BY created_at,id LIMIT 1").fetchone()
    if not row:
        return None
    db.execute("UPDATE wb_ml_jobs SET status='running',lease_owner=?,lease_until=?,fencing=fencing+1,attempt=attempt+1,updated_at=? "
               "WHERE id=? AND status='queued'", (worker_id, moment + lease_seconds, moment, row["id"]))
    job = dict(db.execute("SELECT * FROM wb_ml_jobs WHERE id=?", (row["id"],)).fetchone())
    event(db, job, "lease_claimed", {"phase": job["phase"]}, moment)
    return job


def fenced(db, identifier, worker_id, fencing, now=None, allow_cancel=False):
    moment = time.time() if now is None else now
    row = db.execute("SELECT * FROM wb_ml_jobs WHERE id=?", (identifier,)).fetchone()
    states = {"running", "cancel_requested"} if allow_cancel else {"running"}
    if not row or row["status"] not in states or row["lease_owner"] != worker_id or row["fencing"] != fencing or row["lease_until"] <= moment:
        raise DatasetInvalid("stale_ml_lease")
    return dict(row)


def heartbeat(db, identifier, worker_id, fencing, lease_seconds=30, now=None):
    if not 5 <= lease_seconds <= 120:
        raise ValueError("invalid_ml_lease")
    moment = time.time() if now is None else now
    job = fenced(db, identifier, worker_id, fencing, moment, allow_cancel=True)
    db.execute("UPDATE wb_ml_jobs SET lease_until=?,updated_at=? WHERE id=?", (moment + lease_seconds, moment, identifier))
    return job["status"]


def request_cancel(db, identifier, principal, now=None):
    job = owned_job(db, identifier, principal)
    if job["status"] in {"completed", "failed", "cancelled", "lease_lost"}:
        return job
    if job["status"] == "queued":
        settle(db, job, "cancelled", 0, now=now)
    else:
        db.execute("UPDATE wb_ml_jobs SET status='cancel_requested',updated_at=? WHERE id=?",
                   (time.time() if now is None else now, identifier))
        event(db, job, "cancel_requested", now=now)
    return owned_job(db, identifier, principal)


def settle(db, job, status, measured_seconds, result=None, error_code=None, now=None):
    if status not in {"completed", "failed", "cancelled", "lease_lost"} or not math.isfinite(measured_seconds) or measured_seconds < 0:
        raise ValueError("invalid_cpu_settlement")
    charged = min(job["reserved_seconds"], math.ceil(measured_seconds))
    ledger = db.execute("SELECT * FROM wb_ml_cpu_ledger WHERE job_id=?", (job["id"],)).fetchone()
    if ledger["status"] != "held":
        raise DatasetInvalid("cpu_already_settled")
    moment = time.time() if now is None else now
    db.execute("UPDATE wb_ml_cpu_ledger SET status='settled',charged_seconds=? WHERE job_id=?", (charged, job["id"]))
    db.execute("UPDATE wb_ml_jobs SET status=?,charged_seconds=?,result=?,error_code=?,lease_owner=NULL,lease_until=NULL,updated_at=? WHERE id=?",
               (status, charged, json.dumps(result) if result is not None else None, error_code, moment, job["id"]))
    event(db, job, "cpu_settled", {"seconds": charged, "status": status}, moment)


def finish(db, identifier, worker_id, fencing, measured_seconds, result=None, error_code=None, cancelled=False,
           runtime_reclaimed=False, now=None):
    job = fenced(db, identifier, worker_id, fencing, now, allow_cancel=True)
    if not runtime_reclaimed:
        raise DatasetInvalid("runtime_reclamation_required")
    if job["status"] == "cancel_requested" or cancelled:
        settle(db, job, "cancelled", measured_seconds, now=now)
    else:
        settle(db, job, "failed" if error_code else "completed", measured_seconds, result, error_code, now)


def expire_leases(db, now=None):
    """Fence old writers; never automatically redispatch uncertain fits."""
    moment = time.time() if now is None else now
    rows = db.execute("SELECT * FROM wb_ml_jobs WHERE status IN ('running','cancel_requested') AND lease_until<=?", (moment,)).fetchall()
    for row in rows:
        job = dict(row)
        db.execute("UPDATE wb_ml_jobs SET fencing=fencing+1 WHERE id=?", (job["id"],))
        settle(db, job, "lease_lost", job["reserved_seconds"], error_code="lease_expired_runtime_reclaim_pending", now=moment)
    return [row["id"] for row in rows]
