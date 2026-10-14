"""Reserve before dispatch; uncertain network outcomes remain conservatively charged."""

import json
import os
import time
import uuid
from contextvars import ContextVar
from datetime import UTC, datetime
from decimal import ROUND_CEILING, Decimal

from app.store import connection

call_context = ContextVar("call_context", default={})


class BudgetExceeded(Exception):
    code = "budget_exceeded"


def cost_units(tokens_in, tokens_out, profile):
    if not profile.input_price or not profile.output_price:
        return None
    # Integer micro-USD; price is USD per million tokens.
    return int(
        (
            Decimal(tokens_in) * Decimal(profile.input_price)
            + Decimal(tokens_out) * Decimal(profile.output_price)
        ).to_integral_value(rounding=ROUND_CEILING)
    )


def reserve(context, profile, body):
    if not context.get("run_id"):
        if os.getenv("APP_ENV") == "production":
            raise BudgetExceeded("Production calls require a run identity")
        return None
    # UTF-8 bytes plus a protocol margin conservatively reserve input tokens.
    prompt = len(json.dumps(body, ensure_ascii=False).encode()) * 2 + 1024
    output = int(body.get("max_tokens", 2000))
    tokens = prompt + output
    amount = cost_units(prompt, output, profile)
    if os.getenv("APP_ENV") == "production" and amount is None:
        raise BudgetExceeded("Production live calls require configured prices")
    month = datetime.now(UTC).strftime("%Y-%m")
    tenant = context.get("tenant", "standalone")
    run_id = context["run_id"]
    tenant_tokens = int(os.getenv("AGENT_MONTHLY_TOKEN_LIMIT", "1000000"))
    run_tokens = int(os.getenv("AGENT_RUN_TOKEN_LIMIT", "100000"))
    usd_limit = os.getenv("AGENT_MONTHLY_BUDGET_USD", "")
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        owner = context.get("lease_owner")
        if owner:
            owned = db.execute(
                "SELECT lease_owner FROM runs WHERE id=? AND status='running'", (run_id,)
            ).fetchone()
            if not owned or owned["lease_owner"] != owner:
                raise BudgetExceeded("Worker no longer owns this run")
        monthly = db.execute(
            "SELECT COALESCE(sum(charged_tokens),0) AS tokens, COALESCE(sum(charged_micro_usd),0) AS cost "
            "FROM model_calls WHERE tenant=? AND month=?",
            (tenant, month),
        ).fetchone()
        global_usage = db.execute(
            "SELECT COALESCE(sum(charged_tokens),0) AS tokens, COALESCE(sum(charged_micro_usd),0) AS cost FROM model_calls WHERE month=?",
            (month,),
        ).fetchone()
        global_tokens = int(os.getenv("AGENT_GLOBAL_MONTHLY_TOKEN_LIMIT", "5000000"))
        global_usd = os.getenv("AGENT_GLOBAL_MONTHLY_BUDGET_USD", "")
        if global_usage["tokens"] + tokens > global_tokens:
            raise BudgetExceeded("Platform token budget exceeded")
        if global_usd and (
            amount is None or global_usage["cost"] + amount > int(Decimal(global_usd) * 1_000_000)
        ):
            raise BudgetExceeded("Platform monetary budget exceeded or pricing unknown")
        used = db.execute(
            "SELECT COALESCE(sum(charged_tokens),0) FROM model_calls WHERE run_id=?", (run_id,)
        ).fetchone()[0]
        if monthly["tokens"] + tokens > tenant_tokens or used + tokens > run_tokens:
            raise BudgetExceeded("Token budget exceeded")
        if usd_limit and (amount is None or monthly["cost"] + amount > int(Decimal(usd_limit) * 1_000_000)):
            raise BudgetExceeded("Configured monetary budget exceeded or pricing unknown")
        call_id = str(uuid.uuid4())
        db.execute(
            "INSERT INTO model_calls(id,run_id,tenant,month,stage,provider,model,status,charged_tokens,"
            "charged_micro_usd,reserved_input,reserved_output,created) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                call_id,
                run_id,
                tenant,
                month,
                context.get("stage", "unknown"),
                profile.name,
                profile.model,
                "reserved",
                tokens,
                amount,
                prompt,
                output,
                time.time(),
            ),
        )
    return (call_id, profile, time.monotonic())


def settle(reservation, status, usage=None, error=None):
    if not reservation:
        return
    call_id, profile, started = reservation
    usage = usage or {}
    prompt, output = usage.get("prompt_tokens"), usage.get("completion_tokens")
    known = type(prompt) is int and type(output) is int and prompt >= 0 and output >= 0
    with connection() as db:
        row = db.execute("SELECT * FROM model_calls WHERE id=?", (call_id,)).fetchone()
        if not row or row["status"] != "reserved":
            return
        tokens = prompt + output if known else (0 if status == "failed" else row["charged_tokens"])
        cost = (
            cost_units(prompt, output, profile)
            if known
            else (0 if status == "failed" else row["charged_micro_usd"])
        )
        db.execute(
            "UPDATE model_calls SET status=?,input_tokens=?,output_tokens=?,charged_tokens=?,"
            "charged_micro_usd=?,usage_known=?,error_code=?,duration_ms=? WHERE id=? AND status='reserved'",
            (
                status,
                prompt if known else None,
                output if known else None,
                tokens,
                cost,
                int(known),
                error,
                int((time.monotonic() - started) * 1000),
                call_id,
            ),
        )
    from app.telemetry import emit

    emit(
        "model_call",
        actor=call_context.get().get("actor"),
        call_id=call_id,
        run_id=row["run_id"],
        tenant=row["tenant"],
        stage=row["stage"],
        status=status,
        provider=profile.name,
        error_code=error,
        usage_known=known,
        duration_ms=int((time.monotonic() - started) * 1000),
    )
