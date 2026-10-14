"""Bounded local retention supervisor, separate from Office and ML fit workers."""

import argparse
import json
import os
import time

from app.security import Principal
from app.store import connection, init
from app.workbench.data.datasets import DatasetInvalid
from app.workbench.data.retention import cleanup_retired, retire_expired


def scan_once(limit=20, now=None, retry_seconds=60):
    if not 1 <= limit <= 100 or retry_seconds < 1:
        raise ValueError("invalid_retention_batch")
    moment = time.time() if now is None else now
    with connection() as db:
        if os.getenv("AGENT_DATABASE_URL"):
            role = db.execute("SELECT current_user AS name,rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user").fetchone()
            if role["name"] != "agent_worker" or role["rolsuper"] or role["rolbypassrls"]:
                raise ValueError("retention_worker_role_required")
        version_expr = "(e.detail::jsonb->>'version_id')" if os.getenv("AGENT_DATABASE_URL") else "json_extract(e.detail,'$.version_id')"
        status_expr = "(e.detail::jsonb->>'status')" if os.getenv("AGENT_DATABASE_URL") else "json_extract(e.detail,'$.status')"
        revision_expr = "(e.detail::jsonb->>'policy_revision')::integer" if os.getenv("AGENT_DATABASE_URL") else "json_extract(e.detail,'$.policy_revision')"
        created_epoch = "EXTRACT(EPOCH FROM e.created::timestamptz)" if os.getenv("AGENT_DATABASE_URL") else "((julianday(e.created)-2440587.5)*86400.0)"
        rows = [dict(row) for row in db.execute(
            "SELECT d.id,d.run_id,d.tenant,d.owner,g.payload_hash FROM wb_dataset_versions d "
            "JOIN wb_data_governance_revisions g ON g.version_id=d.id AND g.tenant=d.tenant "
            "WHERE g.revision=(SELECT MAX(x.revision) FROM wb_data_governance_revisions x WHERE x.version_id=d.id AND x.tenant=d.tenant) "
            "AND g.expires_at<=? "
            f"AND NOT EXISTS(SELECT 1 FROM events e WHERE e.run_id=d.run_id AND e.stage='dataset_cleanup' AND {version_expr}=d.id AND {status_expr}='outputs_removed' "
            f"AND COALESCE({revision_expr},0)=COALESCE((SELECT MAX(p.revision) FROM wb_retention_policies p WHERE p.version_id=d.id),0)) "
            f"AND NOT EXISTS(SELECT 1 FROM events e WHERE e.run_id=d.run_id AND e.stage IN ('dataset_cleanup','dataset_retention_attempt') "
            f"AND {version_expr}=d.id AND {created_epoch}>?) "
            f"ORDER BY COALESCE((SELECT MAX({created_epoch}) FROM events e WHERE e.run_id=d.run_id "
            f"AND e.stage IN ('dataset_cleanup','dataset_retention_attempt') AND {version_expr}=d.id),0),"
            "g.expires_at,d.id LIMIT ?", (moment, moment - retry_seconds, limit)).fetchall()]
    results = []
    for row in rows:
        principal = Principal(row["tenant"], row["owner"])
        try:
            retire_expired(principal, row["id"], row["payload_hash"], now=moment)
            result = cleanup_retired(principal, row["id"])
            results.append({"version_id": row["id"], "status": result["status"], "remaining": result["remaining"]})
        except (DatasetInvalid, OSError, ValueError) as error:
            result = {"version_id": row["id"], "status": "retry_required",
                      "code": getattr(error, "code", "retention_control_error")}
            # Invalid policies also need a cooldown, or they can starve later rows.
            with connection(principal) as db:
                db.execute("INSERT INTO events(run_id,stage,detail) VALUES(?,?,?)",
                           (row["run_id"], "dataset_retention_attempt", json.dumps(result)))
            results.append(result)
    return results


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--local-development", action="store_true", required=True)
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--interval", type=int, default=60)
    parser.add_argument("--batch", type=int, default=20)
    args = parser.parse_args()
    if os.getenv("APP_ENV") == "production" or not 10 <= args.interval <= 3600:
        raise ValueError("local_retention_supervisor_only")
    if os.getenv("AGENT_WORKER_DATABASE_URL"):
        os.environ["AGENT_DATABASE_URL"] = os.environ["AGENT_WORKER_DATABASE_URL"]
    init()
    while True:
        results = scan_once(args.batch)
        for result in results:
            print(json.dumps(result), flush=True)
        print(json.dumps({"event": "retention_scan_completed", "processed": len(results)}), flush=True)
        if args.once:
            break
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
