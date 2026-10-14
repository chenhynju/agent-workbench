import json
import os
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, model_validator

from app.graph import Evidence
from app.operations import snapshot_for
from app.providers import ProviderConfigurationError, public_profiles, routing_snapshot
from app.security import Principal, auth, report_digest
from app.store import connection, init
from app.telemetry import emit
from app.workbench.api import router as workbench_router
from app.workbench.data.api import router as data_router
from app.workbench.data.dataset_api import router as dataset_router
from app.workbench.ml.api import router as ml_router


@asynccontextmanager
async def lifespan(app):
    if os.getenv("AGENT_AUTH_MODE", "token") == "bridge":
        if len(os.getenv("AGENT_BRIDGE_SECRET", "")) < 32:
            raise RuntimeError("Set AGENT_BRIDGE_SECRET to at least 32 characters")
    elif len(os.getenv("AGENT_TOKEN", "")) < 24:
        raise RuntimeError("Set AGENT_TOKEN to at least 24 characters")
    if os.getenv("AGENT_MODE", "demo") not in {"demo", "live"}:
        raise RuntimeError("AGENT_MODE must be demo or live")
    if os.getenv("APP_ENV") == "production" and os.getenv("AGENT_AUTH_MODE") != "bridge":
        raise RuntimeError("Production requires signed bridge authentication")
    if os.getenv("AGENT_MODE") == "live":
        profiles = routing_snapshot()
        if os.getenv("APP_ENV") == "production" and any(
            not p["input_price"] or not p["output_price"] for p in profiles.values()
        ):
            raise RuntimeError("Configure production model pricing before accepting live tasks")
    init()
    yield


app = FastAPI(
    title="Agent Workbench",
    lifespan=lifespan,
    docs_url=None if os.getenv("APP_ENV") == "production" else "/docs",
    openapi_url=None if os.getenv("APP_ENV") == "production" else "/openapi.json",
)

app.include_router(workbench_router)
app.include_router(data_router)
app.include_router(dataset_router)
app.include_router(ml_router)


@app.middleware("http")
async def request_events(request, call_next):
    started = time.monotonic()
    request.state.trace_id = str(uuid.uuid4())
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        response.headers["x-trace-id"] = request.state.trace_id
        return response
    finally:
        route = request.scope.get("route")
        emit(
            "http_request",
            tenant=getattr(request.state, "tenant", None),
            actor=getattr(request.state, "actor", None),
            trace_id=request.state.trace_id,
            run_id=getattr(request.state, "run_id", None) or request.path_params.get("run_id"),
            route=getattr(route, "path", "unmatched"),
            status_code=status,
            duration_ms=int((time.monotonic() - started) * 1000),
        )


@app.get("/api/operations")
def operations(tenant=Depends(auth)):
    return snapshot_for(tenant.tenant, tenant.actor, tenant.visibility)


class CreateRun(BaseModel):
    provider: str | None = Field(default=None, pattern=r"^(default|deepseek|qwen|chatglm|custom)$")
    topic: str = Field(min_length=3, max_length=500)
    web_search: bool = False
    evidence: list[Evidence] = Field(min_length=0, max_length=12)

    @model_validator(mode="after")
    def unique_ids(self):
        if not self.evidence and not self.web_search:
            raise ValueError("Supply evidence or enable web search")
        if len({e.id for e in self.evidence}) != len(self.evidence):
            raise ValueError("Evidence IDs must be unique")
        return self


class Decision(BaseModel):
    approved: bool
    report_hash: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")


def owned(db, run_id, principal: Principal):
    run = db.execute("SELECT * FROM runs WHERE id=? AND tenant=?", (run_id, principal.tenant)).fetchone()
    if not run or run["workflow_version"] in {3,4} or (principal.visibility == "self" and run["requester"] != principal.actor):
        raise HTTPException(404, "Run not found")
    return run


@app.get("/health")
def health():
    return {"status": "ok", "mode": os.getenv("AGENT_MODE", "demo")}


@app.get("/")
def index():
    return FileResponse(Path(__file__).parent / "static" / "index.html")


@app.get("/api/status")
def runtime_status(tenant=Depends(auth)):
    with connection(tenant) as db:
        row = db.execute("SELECT MAX(heartbeat) AS heartbeat FROM worker_state").fetchone()
        age = time.time() - row["heartbeat"] if row and row["heartbeat"] else None
    return {
        "mode": os.getenv("AGENT_MODE", "demo"),
        "worker": "up" if age is not None and age < 20 else "down",
        "heartbeat_age_seconds": round(age, 1) if age is not None else None,
        "search_configured": bool(os.getenv("TAVILY_API_KEY")),
        "providers": public_profiles(),
        "storage": "postgresql" if os.getenv("AGENT_DATABASE_URL") else "sqlite",
    }


@app.post("/api/runs", status_code=202)
def create(
    body: CreateRun,
    request: Request,
    idempotency_key: str = Header(min_length=8, max_length=100),
    tenant=Depends(auth),
):
    payload = json.dumps(body.model_dump(), ensure_ascii=False, sort_keys=True)
    with connection(tenant) as db:
        db.execute("BEGIN IMMEDIATE")
        prior = db.execute(
            "SELECT * FROM runs WHERE tenant=? AND request_key=?", (tenant.tenant, idempotency_key)
        ).fetchone()
        if prior:
            if tenant.bridge and prior["requester"] != tenant.actor:
                raise HTTPException(409, "Idempotency key belongs to another requester")
            if prior["input"] != payload:
                raise HTTPException(409, "Idempotency key used with different input")
            request.state.run_id = prior["id"]
            return {"id": prior["id"], "status": prior["status"]}
        count = (
            db.execute("SELECT active_run_count()")
            if os.getenv("AGENT_DATABASE_URL")
            else db.execute(
                "SELECT count(*) FROM runs WHERE tenant=? AND status IN ('queued','running','resume')",
                (tenant.tenant,),
            )
        )
        if count.fetchone()[0] >= 20:
            raise HTTPException(429, "Queue capacity reached")
        if body.web_search and (os.getenv("AGENT_MODE") != "live" or not os.getenv("TAVILY_API_KEY")):
            raise HTTPException(422, "Web search requires live mode and configured search credentials")
        route = None
        if os.getenv("AGENT_MODE", "demo") == "live":
            try:
                route = routing_snapshot(body.provider)
            except ProviderConfigurationError:
                raise HTTPException(422, "Selected provider is not configured") from None
        run_id = str(uuid.uuid4())
        request.state.run_id = run_id
        try:
            db.execute(
                "INSERT INTO runs(id,tenant,request_key,input,requester,mode,routing,workflow_version) VALUES(?,?,?,?,?,?,?,?)",
                (
                    run_id,
                    tenant.tenant,
                    idempotency_key,
                    payload,
                    tenant.actor,
                    os.getenv("AGENT_MODE", "demo"),
                    json.dumps(route) if route else None,
                    2,
                ),
            )
            db.execute(
                "INSERT INTO events(run_id,stage,detail) VALUES(?,?,?)",
                (run_id, "created", json.dumps({"actor": tenant.actor})),
            )
        except integrity_errors():
            raise HTTPException(409, "Concurrent duplicate; retry with same key") from None
    return {"id": run_id, "status": "queued"}


@app.get("/api/runs")
def listing(tenant=Depends(auth)):
    with connection(tenant) as db:
        return [
            dict(r)
            for r in db.execute(
                "SELECT id,status,created,error,requester,mode,json_extract(input,'$.topic') AS topic "
                "FROM runs WHERE tenant=? AND workflow_version<3 AND (?='all' OR requester=?) ORDER BY created DESC,id DESC LIMIT 100",
                (tenant.tenant, tenant.visibility, tenant.actor),
            )
        ]


@app.get("/api/runs/{run_id}")
def detail(run_id: str, tenant=Depends(auth)):
    with connection(tenant) as db:
        r = dict(owned(db, run_id, tenant))
        r["result"] = json.loads(r["result"]) if r["result"] else None
        r["report_hash"] = report_digest(r["result"]) if r["result"] else None
        r["evidence"] = json.loads(r["input"])["evidence"]
        searched = db.execute(
            "SELECT status,evidence,credits,error_code,completed,duration_ms FROM search_calls WHERE run_id=?",
            (run_id,),
        ).fetchone()
        if searched and searched["evidence"]:
            r["evidence"] += json.loads(searched["evidence"])
        r["search"] = (
            {k: searched[k] for k in ("status", "credits", "error_code", "completed", "duration_ms")}
            if searched
            else None
        )
        r["topic"] = json.loads(r["input"])["topic"]
        r["events"] = [
            dict(e) for e in db.execute("SELECT * FROM events WHERE run_id=? ORDER BY id", (run_id,))
        ]
        r["model_calls"] = [
            dict(c)
            for c in db.execute(
                "SELECT id,stage,provider,model,status,input_tokens,output_tokens,charged_tokens,charged_micro_usd,usage_known,error_code,duration_ms "
                "FROM model_calls WHERE run_id=? ORDER BY created,id",
                (run_id,),
            )
        ]
        r["usage"] = {
            "charged_tokens": sum(c["charged_tokens"] for c in r["model_calls"]),
            "estimated_micro_usd": sum(c["charged_micro_usd"] or 0 for c in r["model_calls"]),
            "cost_known": all(c["charged_micro_usd"] is not None for c in r["model_calls"]),
            "uncertain_calls": sum(c["status"] in {"uncertain", "reserved"} for c in r["model_calls"]),
        }
        del r["input"]
        r.pop("routing", None)
        r.pop("lease_owner", None)
        r.pop("lease_until", None)
        return r


@app.post("/api/runs/{run_id}/decision")
def decide(run_id: str, body: Decision, tenant=Depends(auth)):
    with connection(tenant) as db:
        db.execute("BEGIN IMMEDIATE")
        r = owned(db, run_id, tenant)
        if r["status"] != "awaiting_approval":
            raise HTTPException(409, "Run is not awaiting approval")
        if tenant.bridge:
            if r["requester"] == tenant.actor:
                raise HTTPException(403, "A different reviewer must approve or reject this report")
            if body.report_hash != report_digest(json.loads(r["result"])):
                raise HTTPException(409, "Report changed; reload before deciding")
        db.execute("UPDATE runs SET decision=?,status='resume' WHERE id=?", (int(body.approved), run_id))
        db.execute(
            "INSERT INTO events(run_id,stage,detail) VALUES(?,?,?)",
            (
                run_id,
                "human_decision",
                json.dumps(
                    {
                        "approved": body.approved,
                        "tenant": tenant.tenant,
                        "actor": tenant.actor,
                        "report_hash": body.report_hash,
                    }
                ),
            ),
        )
    return {"status": "resume"}


@app.post("/api/runs/{run_id}/cancel")
def cancel(run_id: str, tenant=Depends(auth)):
    with connection(tenant) as db:
        db.execute("BEGIN IMMEDIATE")
        r = owned(db, run_id, tenant)
        if r["status"] not in {"queued", "awaiting_approval", "failed"}:
            raise HTTPException(409, "Only queued, paused, or failed runs can be cancelled")
        db.execute("UPDATE runs SET status='cancelled' WHERE id=?", (run_id,))
        db.execute(
            "INSERT INTO events(run_id,stage,detail) VALUES(?,?,?)",
            (run_id, "cancelled", json.dumps({"actor": tenant.actor})),
        )
    return {"status": "cancelled"}


@app.post("/api/runs/{run_id}/retry")
def retry(run_id: str, tenant=Depends(auth)):
    with connection(tenant) as db:
        db.execute("BEGIN IMMEDIATE")
        r = owned(db, run_id, tenant)
        if r["status"] != "failed":
            raise HTTPException(409, "Only failed runs can be retried")
        db.execute(
            "UPDATE runs SET status=CASE WHEN decision IS NULL THEN 'queued' ELSE 'resume' END WHERE id=?",
            (run_id,),
        )
        db.execute(
            "INSERT INTO events(run_id,stage,detail) VALUES(?,?,?)",
            (run_id, "retry_requested", json.dumps({"actor": tenant.actor})),
        )
    return {"status": "queued"}


def integrity_errors():
    import sqlite3

    import psycopg

    return (sqlite3.IntegrityError, psycopg.IntegrityError)


@app.get("/health/ready")
def ready():
    try:
        with connection() as db:
            db.execute("SELECT 1")
            row = db.execute("SELECT MAX(heartbeat) AS heartbeat FROM worker_state").fetchone()
        if not row or not row["heartbeat"] or time.time() - row["heartbeat"] > 20:
            raise HTTPException(503, "Worker unavailable")
        return {"status": "ready"}
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(503, "Execution storage unavailable") from None
