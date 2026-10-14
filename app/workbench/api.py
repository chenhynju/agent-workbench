import base64
import hashlib
import json
import mimetypes
import re
import shutil
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, Header, HTTPException

from app.providers import ProviderConfigurationError, public_profiles, routing_snapshot
from app.security import auth
from app.store import connection
from app.workbench.contracts import AssetRequest, TaskRequest
from app.workbench.process import invoke
from app.workbench.storage import safe_path, save_asset

router = APIRouter(prefix="/api/workbench")


@router.get("/usage/{month}")
def usage(month: str, principal=Depends(auth)):
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", month):
        raise HTTPException(422, "月份格式无效")
    with connection(principal) as db:
        row = db.execute(
            "SELECT count(*) AS calls,COALESCE(sum(charged_tokens),0) AS tokens,COALESCE(sum(charged_micro_usd),0) AS estimated_micro_usd,COALESCE(sum(CASE WHEN status='uncertain' THEN 1 ELSE 0 END),0) AS uncertain_calls FROM model_calls WHERE tenant=? AND month=?",
            (principal.tenant, month),
        ).fetchone()
        return {"month": month, **dict(row)}


def visible_profile(profile):
    return {key: value for key, value in profile.items() if key != "text"}


def owned_run(db, identifier, principal):
    row = db.execute(
        "SELECT * FROM runs WHERE id=? AND tenant=? AND workflow_version IN (3,4)", (identifier, principal.tenant)
    ).fetchone()
    if not row or (principal.visibility == "self" and row["requester"] != principal.actor):
        raise HTTPException(404, "Task not found")
    return dict(row)


@router.get("/capabilities")
def capabilities(principal=Depends(auth)):
    return {
        "formats": ["csv", "xlsx", "docx", "pptx", "pdf", "txt", "md", "bas", "cls"],
        "outputs": ["docx", "xlsx", "pptx", "charts", "markdown", "vba"],
        "max_upload_bytes": 10_000_000,
        "max_rows": 100000,
        "office_rendering": bool(shutil.which("libreoffice")),
        "vba_execution": False,
        "ocr": False,
        "calendar_booking": "google_oauth_connection_required",
        "providers": public_profiles(),
        "analysis_engine": "pandas / NumPy / seaborn / Matplotlib",
        "analysis_mode": "validated_operations",
        "model_mode": __import__("os").getenv("AGENT_MODE", "demo"),
    }


@router.post("/assets", status_code=201)
def upload(body: AssetRequest, principal=Depends(auth)):
    suffix = Path(body.name).suffix.lower()
    if suffix not in {".csv", ".xlsx", ".docx", ".pptx", ".pdf", ".txt", ".md", ".bas", ".cls"}:
        raise HTTPException(422, "不支持该文件类型")
    try:
        content = base64.b64decode(body.content, validate=True)
        if not 0 < len(content) <= 10_000_000:
            raise ValueError("文件大小必须为 1 字节至 10MB")
        with connection(principal) as db:
            count = db.execute(
                "SELECT count(*) FROM wb_assets WHERE tenant=? AND owner=?",
                (principal.tenant, principal.actor),
            ).fetchone()[0]
            if count >= 100:
                raise ValueError("当前账号达到 100 个文件上限")
        identifier, path, digest = save_asset(body.name, content)
        profile = invoke({"action": "extract", "path": path}, timeout=50)
        with connection(principal) as db:
            db.execute(
                "INSERT INTO wb_assets(id,tenant,owner,name,path,sha256,size,profile) VALUES(?,?,?,?,?,?,?,?)",
                (
                    identifier,
                    principal.tenant,
                    principal.actor,
                    Path(body.name).name,
                    path,
                    digest,
                    len(content),
                    json.dumps(profile, ensure_ascii=False),
                ),
            )
        return {"id": identifier, "name": Path(body.name).name, "profile": visible_profile(profile)}
    except (ValueError, TimeoutError) as error:
        if "path" in locals():
            safe_path(path).unlink(missing_ok=True)
        raise HTTPException(422, str(error)) from None


@router.get("/assets")
def assets(principal=Depends(auth)):
    with connection(principal) as db:
        rows = db.execute(
            "SELECT id,name,size,profile,created FROM wb_assets WHERE tenant=? AND (?='all' OR owner=?) ORDER BY created DESC LIMIT 100",
            (principal.tenant, principal.visibility, principal.actor),
        ).fetchall()
        return [{**dict(row), "profile": visible_profile(json.loads(row["profile"]))} for row in rows]


@router.post("/tasks", status_code=202)
def create(
    body: TaskRequest, idempotency_key: str = Header(min_length=8, max_length=100), principal=Depends(auth)
):
    payload = json.dumps(body.model_dump(), ensure_ascii=False, sort_keys=True)
    with connection(principal) as db:
        db.execute("BEGIN IMMEDIATE")
        prior = db.execute(
            "SELECT * FROM runs WHERE tenant=? AND request_key=?", (principal.tenant, idempotency_key)
        ).fetchone()
        if prior:
            if prior["requester"] != principal.actor or prior["input"] != payload:
                raise HTTPException(409, "幂等标识已对应其他任务")
            return {"id": prior["id"], "status": prior["status"]}
        if body.parent_id:
            owned_run(db, body.parent_id, principal)
        for asset_id in body.assets:
            row = db.execute(
                "SELECT id,owner FROM wb_assets WHERE id=? AND tenant=?", (asset_id, principal.tenant)
            ).fetchone()
            if not row or (principal.visibility == "self" and row["owner"] != principal.actor):
                raise HTTPException(404, "Input file not found")
        active = db.execute(
            "SELECT count(*) FROM runs WHERE tenant=? AND status IN ('queued','running','resume')",
            (principal.tenant,),
        ).fetchone()[0]
        if active >= 10:
            raise HTTPException(429, "任务队列已满")
        identifier = str(uuid.uuid4())
        mode = __import__("os").getenv("AGENT_MODE", "demo")
        try:
            route = routing_snapshot(body.provider) if mode == "live" else {}
        except ProviderConfigurationError:
            raise HTTPException(422, "所选模型尚未完整配置") from None
        db.execute(
            "INSERT INTO runs(id,tenant,request_key,input,requester,mode,routing,workflow_version) VALUES(?,?,?,?,?,?,?,?)",
            (
                identifier,
                principal.tenant,
                idempotency_key,
                payload,
                principal.actor,
                mode,
                json.dumps(route),
                3,
            ),
        )
        db.execute("INSERT INTO events(run_id,stage,detail) VALUES(?,?,?)", (identifier, "created", "{}"))
    return {"id": identifier, "status": "queued"}


@router.get("/tasks")
def tasks(principal=Depends(auth)):
    with connection(principal) as db:
        rows = db.execute(
            "SELECT id,input,status,error,requester,created FROM runs WHERE tenant=? AND workflow_version IN (3,4) AND (?='all' OR requester=?) ORDER BY created DESC LIMIT 100",
            (principal.tenant, principal.visibility, principal.actor),
        ).fetchall()
        return [
            {
                "id": row["id"],
                "status": row["status"],
                "error": row["error"],
                "created": row["created"],
                "goal": json.loads(row["input"])["goal"],
                "kind": json.loads(row["input"])["kind"],
            }
            for row in rows
        ]


@router.get("/tasks/{identifier}")
def detail(identifier: str, principal=Depends(auth)):
    with connection(principal) as db:
        task = owned_run(db, identifier, principal)
        from app.workbench.data.datasets import DatasetInvalid
        from app.workbench.data.governance import enforce_run_access

        try:
            enforce_run_access(db, identifier, principal, "view")
        except DatasetInvalid as error:
            raise HTTPException(403, error.code) from None
        task["input"] = json.loads(task["input"])
        task["input_files"] = [dict(row) for asset_id in task["input"]["assets"] for row in db.execute(
            "SELECT id,name,size,created FROM wb_assets WHERE id=? AND tenant=?", (asset_id, principal.tenant)
        )]
        task["result"] = json.loads(task["result"]) if task["result"] else None
        task.pop("routing", None)
        task["events"] = [
            dict(row)
            for row in db.execute(
                "SELECT id,stage,detail,created FROM events WHERE run_id=? ORDER BY id", (identifier,)
            )
        ]
        task["artifacts"] = [
            {**dict(row), "validation": json.loads(row["validation"])}
            for row in db.execute(
                "SELECT id,name,mime,sha256,size,validation FROM wb_outputs WHERE run_id=? ORDER BY created",
                (identifier,),
            )
        ]
        usage = db.execute(
            "SELECT COALESCE(sum(charged_tokens),0) AS tokens,COALESCE(sum(charged_micro_usd),0) AS micro_usd FROM model_calls WHERE run_id=?",
            (identifier,),
        ).fetchone()
        task["usage"] = dict(usage)
        return task


@router.get("/artifacts/{identifier}")
def download(identifier: str, principal=Depends(auth)):
    with connection(principal) as db:
        row = db.execute("SELECT * FROM wb_outputs WHERE id=?", (identifier,)).fetchone()
        if not row:
            raise HTTPException(404, "Artifact not found")
        owned_run(db, row["run_id"], principal)
        from app.workbench.data.datasets import DatasetInvalid
        from app.workbench.data.governance import enforce_run_download

        try:
            enforce_run_download(db, row["run_id"], principal)
        except DatasetInvalid as error:
            raise HTTPException(403, error.code) from None
        content = safe_path(row["path"]).read_bytes()
        if len(content) > 20_000_000 or hashlib.sha256(content).hexdigest() != row["sha256"]:
            raise HTTPException(409, "成果文件校验失败")
        return {
            "name": row["name"],
            "mime": row["mime"] or mimetypes.guess_type(row["name"])[0],
            "content": base64.b64encode(content).decode(),
        }


@router.post("/tasks/{identifier}/cancel")
def cancel(identifier: str, principal=Depends(auth)):
    with connection(principal) as db:
        run = owned_run(db, identifier, principal)
        if run["status"] not in {"queued", "resume", "running", "waiting_confirmation", "waiting_input", "failed"}:
            raise HTTPException(409, "当前任务不能取消")
        status = "cancel_requested" if run["status"] == "running" else "cancelled"
        updated = db.execute("UPDATE runs SET status=? WHERE id=? AND status=?", (status, identifier, run["status"]))
        if not updated.rowcount:
            raise HTTPException(409, "任务状态已变化，请刷新后操作")
        if run["workflow_version"] == 4 and status == "cancelled":
            db.execute("UPDATE wb_data_plans SET status='cancelled' WHERE run_id=?", (identifier,))
        return {"status": status}
