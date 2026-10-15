"""Independent real-model planning worker; never fits and never auto-retries paid calls."""

import json
import os
import re
import subprocess
import time
import uuid

from fastapi import HTTPException
from pydantic import ValidationError

from app.providers import ProviderError
from app.security import Principal
from app.store import connection, init
from app.usage import BudgetExceeded, call_context
from app.workbench.data.datasets import DatasetInvalid
from app.workbench.data.governance import require_purpose
from app.workbench.ml.agents import propose, write_report
from app.workbench.ml.api import dataset_metadata
from app.workbench.ml.contracts import digest, parse_plan
from app.workbench.ml.jobs import owned_job
from app.workbench.ml.repository import owned_plan, validate_reference


def tick(worker_id):
    now = time.time()
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("UPDATE wb_ml_proposals SET status='failed',error_code='model_outcome_uncertain',fencing=fencing+1,lease_owner=NULL,lease_until=NULL "
                   "WHERE status='running' AND lease_until<=?", (now,))
        row = db.execute("SELECT * FROM wb_ml_proposals WHERE status='queued' ORDER BY created_at,id LIMIT 1").fetchone()
        if not row:
            return False
        job = dict(row)
        db.execute("UPDATE wb_ml_proposals SET status='running',lease_owner=?,lease_until=?,fencing=fencing+1 WHERE id=?",
                   (worker_id, now + 420, job["id"]))
        fencing = job["fencing"] + 1
    principal = Principal(job["tenant"], job["owner"])
    token = call_context.set({"run_id": job["id"], "tenant": job["tenant"], "actor": job["owner"], "routing": json.loads(job["routing"])})
    try:
        with connection(principal) as db:
            if not job["governance_hash"]:
                raise ValueError("proposal_governance_reference_required")
            require_purpose(db, job["version_id"], principal, "llm_profile", job["governance_hash"])
        if job["kind"] == "report":
            with connection(principal) as db:
                parent = owned_job(db, job["parent_job_id"], principal)
                confirmed = parse_plan(owned_plan(db, parent["plan_id"], principal)["payload"])
            if parent["status"] != "completed" or not parent["result"]:
                raise ValueError("report_result_unavailable")
            output = json.loads(parent["result"])
            if digest({"mode": "report", "job_id": parent["id"], "result_hash": digest(output)}) != job["request_hash"]:
                raise ValueError("report_result_changed")
            reference = output.get("prediction_ref")
            if reference:
                with connection(principal) as db:
                    require_purpose(db, reference["version_id"], principal, "llm_profile", reference["governance_hash"])
            def aggregates(value):
                if isinstance(value, dict):
                    return {k: aggregates(v) for k, v in value.items() if k not in {"runtime", "frozen", "frozen_sha256", "errors", "predictions", "row_ids", "labels", "projection", "scores", "flags"}}
                return value
            facts = {"job_ids": [parent["id"]], "phase": parent["phase"], "metrics": aggregates(output), "production_enabled": False,
                     "user_declared_context": {"goal": confirmed.goal, "task": confirmed.task, "sample_unit": confirmed.sample_unit}}
            if output.get("predictions"):
                facts["prediction_count"] = len(output["predictions"])
            result = write_report(job["id"], facts)
            from app.workbench.ml.report_export import export
            result["office"] = export(job["id"], job["version_id"], principal, result, facts)
            with connection(principal) as db:
                require_purpose(db, job["version_id"], principal, "llm_profile", job["governance_hash"])
                db.execute("UPDATE wb_ml_proposals SET status=?,result=?,lease_owner=NULL,lease_until=NULL WHERE id=? AND lease_owner=? AND fencing=? AND status='running' AND lease_until>?",
                           ("ready" if result["review"]["accepted"] else "needs_input", json.dumps(result), job["id"], worker_id, fencing, time.time()))
            return True
        metadata = dataset_metadata(uuid.UUID(job["version_id"]), principal)
        metadata["dictionary"]["columns"] = [f for f in metadata["dictionary"]["columns"] if f["privacy"] in {"public", "internal"}]
        metadata.pop("local_training", None)
        proposal, review = propose(job["id"], metadata, job["goal"])
        if review.accepted and (not proposal.plan or proposal.questions or proposal.plan.questions):
            raise ValueError("reviewer_incomplete_plan_accepted")
        if proposal.plan:
            try:
                with connection(principal) as db:
                    validate_reference(db, proposal.plan, principal)
            except DatasetInvalid as error:
                # Keep a reviewable proposal, but never approve a model's metadata mismatch.
                review.accepted = False
                review.issues = list(dict.fromkeys([*review.issues, str(error)]))[:10]
                proposal.questions = list(dict.fromkeys([*proposal.questions, "请核对数据字典与实验字段：" + str(error)]))[:10]
                proposal.plan.questions = proposal.questions
        result = {"proposal": proposal.model_dump(mode="json"), "review": review.model_dump(mode="json")}
        with connection(principal) as db:
            require_purpose(db, job["version_id"], principal, "llm_profile", metadata["dataset_ref"]["governance_hash"])
            db.execute("UPDATE wb_ml_proposals SET status=?,result=?,lease_owner=NULL,lease_until=NULL "
                       "WHERE id=? AND lease_owner=? AND fencing=? AND status='running' AND lease_until>?",
                       ("ready" if review.accepted else "needs_input", json.dumps(result), job["id"], worker_id, fencing, time.time()))
    except (ValueError, HTTPException, OSError, ProviderError, BudgetExceeded, subprocess.SubprocessError) as error:
        code = getattr(error, "code", None)
        if not code:
            code = "model_schema_invalid" if isinstance(error, ValidationError) else "model_planning_failed"
            if isinstance(error, subprocess.TimeoutExpired):
                code = 'report_tool_timeout'
            if isinstance(error, ValueError) and re.fullmatch(r"[a-z][a-z0-9_]{2,80}", str(error)):
                code = str(error)
        with connection() as db:
            db.execute("UPDATE wb_ml_proposals SET status='failed',error_code=?,lease_owner=NULL,lease_until=NULL "
                       "WHERE id=? AND lease_owner=? AND fencing=? AND status='running'",
                       (code, job["id"], worker_id, fencing))
    finally:
        call_context.reset(token)
    return True


def main():
    if os.getenv("APP_ENV") == "production" or os.getenv("AGENT_MODE") != "live":
        raise ValueError("local_live_planning_worker_only")
    if os.getenv("AGENT_WORKER_DATABASE_URL"):
        os.environ["AGENT_DATABASE_URL"] = os.environ["AGENT_WORKER_DATABASE_URL"]
    init()
    identifier = str(uuid.uuid4())
    while True:
        if not tick(identifier):
            time.sleep(1)


if __name__ == "__main__":
    main()
