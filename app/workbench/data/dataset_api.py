import json
import time
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from app.security import auth
from app.store import connection
from app.workbench.data.datasets import (
    DatasetInvalid,
    snapshot_metadata,
    summary,
    version_detail,
    visible_version,
)
from app.workbench.data.governance import Dictionary, backfill_verified, publish_dictionary
from app.workbench.data.lifecycle import PolicyRequest, latest_policy, publish_policy, version_row

router = APIRouter(prefix="/api/workbench/datasets")


@router.get("/{identifier}/retention")
def retention_status(identifier: uuid.UUID, principal=Depends(auth)):
    # Tombstone metadata remains readable after data access is retired; no paths/rows.
    with connection(principal) as db:
        row = version_row(db, str(identifier), principal)
        revision, policy = latest_policy(db, str(identifier))
        audit = db.execute("SELECT detail FROM events WHERE run_id=? AND stage='dataset_cleanup' ORDER BY id DESC", (row["run_id"],)).fetchall()
        last = next((json.loads(e["detail"]) for e in audit if json.loads(e["detail"]).get("version_id") == str(identifier)), None)
        return {"revision": revision, "policy": policy.model_dump(mode="json"), "last_cleanup": last}


@router.post("/{identifier}/retention")
def save_retention(identifier: uuid.UUID, request: PolicyRequest, principal=Depends(auth)):
    try:
        with connection(principal) as db:
            db.execute("BEGIN IMMEDIATE")
            return publish_policy(db, str(identifier), principal, request)
    except DatasetInvalid as error:
        raise HTTPException(409, error.code) from None


class GovernanceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    expected_revision: int = Field(ge=0)
    dictionary: Dictionary


@router.get("")
def list_versions(limit: int = Query(default=20, ge=1, le=50), cursor: uuid.UUID | None = None,
                  run_id: uuid.UUID | None = None, principal=Depends(auth)):
    query = (
        "SELECT d.* FROM wb_dataset_versions d JOIN runs r ON r.id=d.run_id AND r.tenant=d.tenant "
        "WHERE d.tenant=? AND r.workflow_version=4 AND r.status='completed'"
    )
    params = [principal.tenant]
    if principal.visibility == "self":
        query += " AND d.owner=? AND r.requester=?"
        params += [principal.actor, principal.actor]
    if cursor:
        query += " AND d.id<?"
        params.append(str(cursor))
    if run_id:
        query += " AND d.run_id=?"
        params.append(str(run_id))
    with connection(principal) as db:
        rows = db.execute(query + " ORDER BY d.id DESC LIMIT ?", (*params, limit + 1)).fetchall()
    return {"items": [summary(dict(row)) for row in rows[:limit]],
            "next_cursor": rows[limit - 1]["id"] if len(rows) > limit else None}


@router.get("/{identifier}")
def detail(identifier: uuid.UUID, principal=Depends(auth)):
    # Snapshot DB authorization/metadata first. No file reading inside the transaction.
    with connection(principal) as db:
        row = visible_version(db, str(identifier), principal)
        metadata = snapshot_metadata(db, row)
    return version_detail(row, metadata)


@router.get("/{identifier}/governance")
def governance(identifier: uuid.UUID, principal=Depends(auth)):
    with connection(principal) as db:
        visible_version(db, str(identifier), principal)
        schema = db.execute("SELECT id,schema_hash FROM wb_dataset_schemas WHERE version_id=? AND tenant=?",
                            (str(identifier), principal.tenant)).fetchone()
        revision = db.execute("SELECT * FROM wb_data_governance_revisions WHERE version_id=? AND tenant=? "
                              "ORDER BY revision DESC LIMIT 1", (str(identifier), principal.tenant)).fetchone()
    return {"schema": dict(schema) if schema else None, "revision": revision["revision"] if revision else 0,
            "governance_hash": revision["payload_hash"] if revision else None,
            "status": "expired" if revision and revision["expires_at"] <= time.time() else "configured" if revision else "not_configured",
            "dictionary": json.loads(revision["payload"]) if revision else None}


@router.post("/{identifier}/governance")
def save_governance(identifier: uuid.UUID, request: GovernanceRequest, principal=Depends(auth)):
    with connection(principal) as db:
        row = visible_version(db, str(identifier), principal)
        if row["owner"] != principal.actor:
            raise HTTPException(403, "只有来源创建者可发布治理版本")
        metadata = snapshot_metadata(db, row)
    # Bytes/hash checks outside the write transaction. No CSV reverse-parsing.
    detail = version_detail(row, metadata)
    if detail["verification"] != "verified":
        raise HTTPException(409, "来源核验失效，不能发布治理版本")
    try:
        with connection(principal) as db:
            db.execute("BEGIN IMMEDIATE")
            backfill_verified(db, row, detail, principal)
            return publish_dictionary(db, str(identifier), principal, request.dictionary, request.expected_revision)
    except DatasetInvalid as error:
        raise HTTPException(409, error.code) from None
