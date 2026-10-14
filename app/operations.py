import json
import os
import time
from pathlib import Path

SAFE_LOG = {
    "id",
    "ts",
    "service",
    "event",
    "level",
    "tenant",
    "run_id",
    "trace_id",
    "stage",
    "status",
    "error_code",
    "status_code",
    "duration_ms",
    "provider",
    "actor", "credits",
    "result_count",
}
SAFE_ALERT = {
    "id",
    "rule",
    "severity",
    "status",
    "tenant",
    "run_id",
    "first_seen",
    "last_seen",
    "resolved_at",
    "summary",
    "value",
    "test_drill",
    "event",
    "ts",
    "alert_id", "actor",
}


def snapshot_for(tenant, actor=None, visibility="all"):
    path = os.getenv("MONITOR_SNAPSHOT_PATH")
    empty = {"configured": False, "stale": True, "alerts": [], "logs": [], "metrics": {}}
    if not path:
        return empty
    try:
        source = Path(path)
        if source.stat().st_size > 2_000_000:
            return empty
        data = json.loads(source.read_text(encoding="utf-8"))
        generated = float(data["generated_at"])
        result = {"configured": True, "generated_at": generated, "stale": time.time() - generated > 60}
        for name, allowed, limit in [
            ("alerts", SAFE_ALERT, 100),
            ("alert_events", SAFE_ALERT, 200),
            ("logs", SAFE_LOG, 200),
        ]:
            rows = [
                row
                for row in data.get(name, [])
                if isinstance(row, dict) and (row.get("tenant") == tenant or row.get("tenant") is None)
                and (visibility == "all" or row.get("tenant") is None or row.get("actor") == actor)
            ]
            result[name] = [{k: v for k, v in row.items() if k in allowed} for row in rows[:limit]]
        metric_names = {
            "cpu_percent",
            "memory_percent",
            "disk_percent",
            "workers_alive",
            "workers_expected",
            "backup_age_hours",
            "console_ready",
            "execution_ready",
            "database_ready",
            "public_ready",
        }
        result["metrics"] = {k: v for k, v in data.get("metrics", {}).items() if k in metric_names}
        return result
    except (OSError, ValueError, TypeError, KeyError):
        return empty
