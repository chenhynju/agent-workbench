"""Allowlisted operational events: never accept free-form messages or payloads."""

import json
import math
import sys
import time
import uuid

EVENTS = {
    "http_request",
    "workflow_event",
    "run_claimed",
    "run_finished",
    "run_failed",
    "model_call",
    "search_completed",
    "search_failed",
    "worker_heartbeat_failed",
    "worker_lease_failed",
    "worker_started",
}
IDS = {"tenant", "run_id", "trace_id", "call_id", "worker_id", "actor"}
TEXT = {"stage", "status", "provider", "error_code", "route"}
NUMBERS = {"status_code", "duration_ms", "result_count", "credits", "usage_known"}


def safe_event(event, **fields):
    import re

    if event not in EVENTS:
        raise ValueError("Unknown operational event")
    result = {"ts": time.time(), "event": event, "level": "error" if event.endswith("failed") else "info"}
    for name, value in fields.items():
        if name in IDS:
            if name in {"tenant", "actor"} and isinstance(value, str) and re.fullmatch(r"c[a-z0-9]{24}", value):
                result[name] = value
                continue
            try:
                result[name] = str(uuid.UUID(str(value)))
            except (ValueError, TypeError, AttributeError):
                if name == "tenant" and value is not None:
                    result[name] = "invalid-tenant"
                continue
        elif name in TEXT and isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_./:{}-]{1,120}", value):
            if not value.lower().startswith(("sk-", "tvly-")):
                result[name] = value
        elif (
            name in NUMBERS
            and type(value) in (int, float, bool)
            and math.isfinite(value)
            and 0 <= value <= 1e12
        ):
            result[name] = value
    return result


def emit(event, **fields):
    try:
        sys.stdout.write(json.dumps(safe_event(event, **fields)) + "\n")
        sys.stdout.flush()
    except (OSError, ValueError):
        # Logging failure must not cause a paid model operation to be retried.
        pass
