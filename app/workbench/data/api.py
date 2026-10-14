import json
import os
import time
import uuid

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import Field

from app.providers import ProviderConfigurationError, routing_snapshot
from app.security import auth, report_digest
from app.store import connection
from app.workbench.api import owned_run
from app.workbench.contracts import TaskRequest
from app.workbench.data.contracts import DataPlan, Strict

router = APIRouter(prefix="/api/workbench/data-plans")


class Revision(Strict):
    revision: int = Field(ge=1)
    plan: DataPlan


class Confirmation(Strict):
    revision: int = Field(ge=1)
    plan_hash: str = Field(min_length=64, max_length=64)


@router.post("", status_code=202)
def create(
    body: TaskRequest, idempotency_key: str = Header(alias="Idempotency-Key", min_length=8, max_length=100), principal=Depends(auth)
):
    if (
        not body.assets
        or len(set(body.assets)) != len(body.assets)
        or body.outputs != ["xlsx"]
        or body.kind != "analysis"
    ):
        raise HTTPException(422, "数据方案需要1至5个不同输入文件、分析类型和Excel交付格式")
    payload = body.model_dump()
    payload["data_stage"] = "plan"
    with connection(principal) as db:
        db.execute("BEGIN IMMEDIATE")
        prior = db.execute(
            "SELECT * FROM runs WHERE tenant=? AND request_key=?", (principal.tenant, idempotency_key)
        ).fetchone()
        if prior:
            original = json.loads(prior["input"])
            original.pop("plan_revision", None)
            original["data_stage"] = "plan"
            if prior["requester"] != principal.actor:
                raise HTTPException(404, "方案不存在")
            if prior["workflow_version"] != 4 or report_digest(original) != report_digest(payload):
                raise HTTPException(409, "幂等标识已对应其他输入")
            return {"id": prior["id"], "status": prior["status"]}
        active = db.execute(
            "SELECT count(*) FROM runs WHERE tenant=? AND status IN ('queued','running','resume')",
            (principal.tenant,),
        ).fetchone()[0]
        if active >= 10:
            raise HTTPException(429, "任务队列已满")
        if body.parent_id:
            owned_run(db, body.parent_id, principal)
        for identifier in body.assets:
            row = db.execute(
                "SELECT name,owner FROM wb_assets WHERE id=? AND tenant=?", (identifier, principal.tenant)
            ).fetchone()
            if not row or (principal.visibility == "self" and row["owner"] != principal.actor):
                raise HTTPException(404, "输入文件不存在")
            if not row["name"].lower().endswith((".csv", ".xlsx")):
                raise HTTPException(422, "清洗方案仅支持CSV/XLSX")
        mode = os.getenv("AGENT_MODE", "demo")
        try:
            routing = routing_snapshot(body.provider) if mode == "live" else {}
        except ProviderConfigurationError:
            raise HTTPException(422, "所选模型未完整配置") from None
        identifier = str(uuid.uuid4())
        db.execute(
            "INSERT INTO runs(id,tenant,request_key,input,requester,mode,routing,workflow_version) VALUES(?,?,?,?,?,?,?,4)",
            (
                identifier,
                principal.tenant,
                idempotency_key,
                json.dumps(payload, ensure_ascii=False),
                principal.actor,
                mode,
                json.dumps(routing),
            ),
        )
        db.execute(
            "INSERT INTO events(run_id,stage,detail) VALUES(?,?,?)", (identifier, "data_plan_created", "{}")
        )
    return {"id": identifier, "status": "queued"}


def editable(db, identifier, principal):
    run = owned_run(db, identifier, principal)
    if run["workflow_version"] != 4 or run["requester"] != principal.actor:
        raise HTTPException(403, "仅方案创建人可以修改或确认")
    row = db.execute(
        "SELECT * FROM wb_data_plans WHERE run_id=? AND tenant=?", (identifier, principal.tenant)
    ).fetchone()
    if row is None:
        raise HTTPException(409, "方案尚未生成")
    return run, dict(row)


@router.get("/{identifier}")
def detail(identifier: str, principal=Depends(auth)):
    with connection(principal) as db:
        run = owned_run(db, identifier, principal)
        if run["workflow_version"] != 4:
            raise HTTPException(404, "方案不存在")
        row = db.execute(
            "SELECT * FROM wb_data_plans WHERE run_id=? AND tenant=?", (identifier, principal.tenant)
        ).fetchone()
        return {
            "id": identifier,
            "status": run["status"],
            "plan": json.loads(row["payload"]) if row else None,
            "plan_hash": row["payload_hash"] if row else None,
            "revision": row["revision"] if row else None,
            "expires": row["expires"] if row else None,
        }


@router.post("/{identifier}/revise")
def revise(identifier: str, body: Revision, principal=Depends(auth)):
    with connection(principal) as db:
        db.execute("BEGIN IMMEDIATE")
        run, row = editable(db, identifier, principal)
        if (
            row["status"] != "draft"
            or run["status"] not in {"waiting_confirmation", "waiting_input"}
            or row["revision"] != body.revision
        ):
            raise HTTPException(409, "方案版本或状态已变化，请重新加载")
        for source in body.plan.sources + ([body.plan.join.source] if body.plan.join else []):
            if source.index >= len(json.loads(run["input"])["assets"]):
                raise HTTPException(422, "来源索引越界")
        payload = body.plan.model_dump()
        digest = report_digest(payload)
        db.execute(
            "UPDATE wb_data_plans SET payload=?,payload_hash=?,revision=revision+1,expires=? WHERE run_id=?",
            (json.dumps(payload, ensure_ascii=False), digest, time.time() + 86400, identifier),
        )
        result = json.loads(run["result"] or "{}")
        result.update(plan=payload, questions=body.plan.questions)
        db.execute(
            "UPDATE runs SET status=?,result=? WHERE id=?",
            (
                "waiting_input" if body.plan.questions else "waiting_confirmation",
                json.dumps(result, ensure_ascii=False),
                identifier,
            ),
        )
        db.execute(
            "INSERT INTO events(run_id,stage,detail) VALUES(?,?,?)",
            (identifier, "data_plan_revised", json.dumps({"revision": body.revision + 1})),
        )
    return {"revision": body.revision + 1, "plan_hash": digest}


@router.post("/{identifier}/confirm")
def confirm(identifier: str, body: Confirmation, principal=Depends(auth)):
    with connection(principal) as db:
        db.execute("BEGIN IMMEDIATE")
        run, row = editable(db, identifier, principal)
        if row["revision"] != body.revision or row["payload_hash"] != body.plan_hash:
            raise HTTPException(409, "确认内容与最新方案不一致")
        if row["confirmed_hash"] == body.plan_hash:
            return {"id": identifier, "status": run["status"]}
        if (
            row["status"] != "draft"
            or run["status"] != "waiting_confirmation"
            or row["expires"] < time.time()
        ):
            raise HTTPException(409, "方案未就绪或已过期")
        plan = DataPlan.model_validate_json(row["payload"])
        if plan.questions:
            raise HTTPException(422, "方案仍有待回答问题")
        active = db.execute(
            "SELECT count(*) FROM runs WHERE tenant=? AND status IN ('queued','running','resume')",
            (principal.tenant,),
        ).fetchone()[0]
        if active >= 10:
            raise HTTPException(429, "任务队列已满，请稍后确认")
        payload = json.loads(run["input"])
        payload.update(data_stage="execute", plan_revision=row["revision"])
        db.execute(
            "UPDATE wb_data_plans SET status='confirmed',confirmed_hash=? WHERE run_id=?",
            (body.plan_hash, identifier),
        )
        db.execute(
            "UPDATE runs SET input=?,status='resume',error=NULL WHERE id=?",
            (json.dumps(payload, ensure_ascii=False), identifier),
        )
        db.execute(
            "INSERT INTO events(run_id,stage,detail) VALUES(?,?,?)",
            (
                identifier,
                "data_plan_confirmed",
                json.dumps({"revision": row["revision"], "plan_hash": body.plan_hash}),
            ),
        )
    return {"id": identifier, "status": "resume"}
