"""Single-host centralized sanitized logs and persistent firing/resolved alert history."""

import hashlib
import json
import logging
import os
import shutil
import sqlite3
import subprocess
import sys
import time
import uuid
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from urllib.request import ProxyHandler, build_opener

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.monitor_rules import evaluate
from app.telemetry import EVENTS, safe_event

DIRECTORY = Path(os.getenv("MONITOR_DATA_DIR", "/opt/agent-workbench/shared/monitoring"))
INTERVAL = int(os.getenv("MONITOR_INTERVAL_SECONDS", "15"))
SQL = """SELECT json_build_object(
'run_scopes',COALESCE((SELECT json_agg(x) FROM (SELECT id,tenant,requester FROM agent_data.runs WHERE created::timestamptz>now()-interval '7 days' ORDER BY created DESC LIMIT 1000) x),'[]'::json),
'workers_alive',(SELECT count(*) FROM agent_data.worker_state WHERE heartbeat>extract(epoch FROM now())-20),
'failed_runs',COALESCE((SELECT json_agg(x) FROM (SELECT id,tenant,requester,error FROM agent_data.runs WHERE status='failed' AND created::timestamptz>now()-interval '24 hours' LIMIT 100) x),'[]'::json),
'uncertain_models',COALESCE((SELECT json_agg(x) FROM (SELECT c.run_id,c.tenant,c.error_code,r.requester FROM agent_data.model_calls c JOIN agent_data.runs r ON r.id=c.run_id WHERE (c.status IN ('uncertain','succeeded') AND c.usage_known=0 OR c.status='reserved' AND c.created<extract(epoch FROM now())-120) LIMIT 100) x),'[]'::json),
'failed_searches',COALESCE((SELECT json_agg(x) FROM (SELECT c.run_id,c.tenant,c.error_code,r.requester FROM agent_data.search_calls c JOIN agent_data.runs r ON r.id=c.run_id WHERE c.status IN ('failed','uncertain') OR c.status='started' AND c.created<extract(epoch FROM now())-120 LIMIT 100) x),'[]'::json)
);"""


def command(args, timeout=6):
    result = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
    if result.returncode:
        raise RuntimeError("collector_command_failed")
    return result.stdout


class Collector:
    def __init__(self, directory=DIRECTORY):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o750)
        self.db = sqlite3.connect(self.directory / "events.sqlite3")
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript("""CREATE TABLE IF NOT EXISTS logs(id TEXT PRIMARY KEY, ts REAL, tenant TEXT, payload TEXT);
          CREATE INDEX IF NOT EXISTS logs_ts ON logs(ts);
          CREATE TABLE IF NOT EXISTS alerts(id TEXT PRIMARY KEY, payload TEXT, misses INTEGER DEFAULT 0, hits INTEGER DEFAULT 0);
          CREATE TABLE IF NOT EXISTS cursors(service TEXT PRIMARY KEY, since REAL);
          CREATE TABLE IF NOT EXISTS alert_events(id TEXT PRIMARY KEY,ts REAL,tenant TEXT,payload TEXT);""")
        self.logger = logging.getLogger("monitor-" + str(self.directory))
        self.logger.setLevel(logging.INFO)
        handler = RotatingFileHandler(
            self.directory / "alerts.jsonl", maxBytes=5_000_000, backupCount=4, encoding="utf-8"
        )
        handler.setFormatter(logging.Formatter("%(message)s"))
        self.logger.addHandler(handler)
        self.previous_cpu = None
        self.run_scopes = {}

    def ingest(self, service, raw):
        try:
            data = json.loads(raw)
            event = data.get("event")
            if event not in EVENTS:
                # Nest bootstrap/error logs: never persist arbitrary msg or trace strings.
                if data.get("level") not in {"error", "fatal", "warn"}:
                    return
                data = {
                    "event": "http_request",
                    "error_code": "console_service_error",
                    "ts": data.get("ts", time.time()),
                    "status_code": 500 if data["level"] in {"error", "fatal"} else 400,
                }
                event = data["event"]
            fields = {k: v for k, v in data.items() if k not in {"event", "ts", "level"}}
            safe = safe_event(event, **fields)
            timestamp = data.get("ts", time.time())
            if isinstance(timestamp, str):
                timestamp = datetime.fromisoformat(timestamp.replace("Z", "+00:00")).timestamp()
            safe["ts"] = float(timestamp)
            safe["service"] = service
            self.attribute(safe)
            if safe.get("status_code", 0) >= 500 or safe.get("status") == "failed":
                safe["level"] = "error"
            elif safe.get("status_code", 0) >= 400 or safe.get("status") == "uncertain":
                safe["level"] = "warn"
            identity = hashlib.sha256(json.dumps(safe, sort_keys=True).encode()).hexdigest()
            safe["id"] = identity
            self.db.execute(
                "INSERT OR IGNORE INTO logs VALUES(?,?,?,?)",
                (identity, safe["ts"], safe.get("tenant"), json.dumps(safe)),
            )
        except (ValueError, TypeError, KeyError, OverflowError):
            return

    def attribute(self, row):
        scope = self.run_scopes.get(row.get("run_id"))
        if scope and row.get("tenant") in {None, "invalid-tenant"}:
            row["tenant"] = scope["tenant"]
            if row.get("event") != "http_request" and not row.get("actor"):
                row["actor"] = scope["requester"]

    def reconcile_scopes(self):
        for row in self.db.execute("SELECT id,payload FROM logs WHERE tenant='invalid-tenant'").fetchall():
            payload = json.loads(row["payload"])
            self.attribute(payload)
            if payload.get("tenant") != "invalid-tenant":
                self.db.execute("UPDATE logs SET tenant=?,payload=? WHERE id=?", (payload["tenant"], json.dumps(payload), row["id"]))
        self.db.commit()

    def record_alerts(self, conditions, now=None):
        now = now or time.time()
        present = set()
        for condition in conditions:
            identity = "|".join(str(condition.get(k) or "") for k in ["rule", "tenant", "run_id"])
            if identity in present:
                continue
            present.add(identity)
            row = self.db.execute("SELECT * FROM alerts WHERE id=?", (identity,)).fetchone()
            payload = (
                json.loads(row["payload"])
                if row
                else {**condition, "id": identity, "status": "pending", "first_seen": now}
            )
            hits = (row["hits"] if row else 0) + 1
            payload.update(condition, last_seen=now)
            if hits >= 2 and payload["status"] != "firing":
                payload.update(status="firing", first_seen=now, resolved_at=None)
                self.transition("alert_firing", payload, now)
            self.db.execute(
                "INSERT INTO alerts VALUES(?,?,0,?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload, misses=0, hits=excluded.hits",
                (identity, json.dumps(payload, ensure_ascii=False), hits),
            )
        for row in self.db.execute("SELECT * FROM alerts").fetchall():
            if row["id"] in present:
                continue
            payload = json.loads(row["payload"])
            misses = row["misses"] + 1
            if payload["status"] in {"pending", "firing"} and misses >= 2:
                was_firing = payload["status"] == "firing"
                payload.update(status="resolved", resolved_at=now, last_seen=now)
                if was_firing:
                    self.transition("alert_resolved", payload, now)
            self.db.execute(
                "UPDATE alerts SET payload=?,misses=?,hits=0 WHERE id=?",
                (json.dumps(payload, ensure_ascii=False), misses, row["id"]),
            )
        self.db.commit()

    def transition(self, event, payload, now):
        record = {**payload, "event": event, "ts": now, "alert_id": payload["id"], "id": str(uuid.uuid4())}
        self.logger.info(json.dumps(record, ensure_ascii=False))
        self.db.execute(
            "INSERT INTO alert_events VALUES(?,?,?,?)",
            (record["id"], now, record.get("tenant"), json.dumps(record, ensure_ascii=False)),
        )

    def collect_logs(self, containers):
        for item in containers:
            service = item["Names"][0].lstrip("/")
            row = self.db.execute("SELECT since FROM cursors WHERE service=?", (service,)).fetchone()
            since = row["since"] if row else time.time() - 300
            until = time.time()
            try:
                # Timestamps/cursors persist; overlap is deduplicated by normalized record identity.
                result = subprocess.run(
                    [
                        "docker",
                        "logs",
                        "--since",
                        str(int(since) - 2),
                        "--until",
                        str(int(until)),
                        "--tail",
                        "2000",
                        service,
                    ],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    timeout=6,
                )
                for stream in [result.stdout, result.stderr]:
                    for line in stream.decode(errors="replace").splitlines():
                        if len(line) <= 16000:
                            self.ingest(service, line)
                self.db.execute(
                    "INSERT INTO cursors VALUES(?,?) ON CONFLICT(service) DO UPDATE SET since=excluded.since",
                    (service, until),
                )
            except subprocess.TimeoutExpired:
                continue
        self.db.commit()

    def collect(self):
        now = time.time()
        metrics = {"workers_expected": 2, "workers_alive": 0, "database_ready": False}
        try:
            names = (
                command(
                    [
                        "docker",
                        "ps",
                        "-a",
                        "--filter",
                        "label=com.docker.compose.project=agent-workbench",
                        "--format",
                        "{{.Names}}",
                    ]
                )
                .decode()
                .split()
            )
            containers = [{"Names": [name]} for name in names]
        except (RuntimeError, ValueError, subprocess.TimeoutExpired):
            containers = []
        try:
            business = json.loads(
                command(
                    [
                        "docker",
                        "exec",
                        "agent-workbench-postgres-1",
                        "psql",
                        "-U",
                        "agent_monitor",
                        "-d",
                        "workbench",
                        "-At",
                        "-c",
                        SQL,
                    ]
                )
            )
            metrics.update(workers_alive=business["workers_alive"], database_ready=True)
        except (RuntimeError, ValueError, subprocess.TimeoutExpired):
            business = {}
        self.run_scopes = {row["id"]: row for row in business.get("run_scopes", [])}
        self.reconcile_scopes()
        self.collect_logs(containers)
        opener = build_opener(ProxyHandler({}))
        try:
            with opener.open("http://127.0.0.1:3161/api/v1/health/ready", timeout=4) as r:
                metrics["console_ready"] = r.status == 200
        except Exception:
            metrics["console_ready"] = False
        try:
            with opener.open("https://agent.purelamp.uk/api/v1/health/ready", timeout=5) as r:
                metrics["public_ready"] = r.status == 200 and json.load(r).get("status") == "ok"
        except Exception:
            metrics["public_ready"] = False
        try:
            command(
                [
                    "docker",
                    "exec",
                    "agent-workbench-execution-api-1",
                    "python",
                    "-c",
                    "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/health/ready',timeout=3)",
                ],
                timeout=5,
            )
            metrics["execution_ready"] = True
        except (RuntimeError, subprocess.TimeoutExpired):
            metrics["execution_ready"] = False
        memory = {
            line.split(":")[0]: int(line.split()[1])
            for line in Path("/proc/meminfo").read_text().splitlines()
        }
        metrics["memory_percent"] = round(100 * (1 - memory["MemAvailable"] / memory["MemTotal"]), 1)
        disk = shutil.disk_usage("/")
        metrics["disk_percent"] = round(100 * disk.used / disk.total, 1)
        cpu = [int(x) for x in Path("/proc/stat").read_text().splitlines()[0].split()[1:9]]
        totals = sum(cpu)
        idle = cpu[3] + cpu[4]
        metrics["cpu_percent"] = (
            0
            if self.previous_cpu is None or totals <= self.previous_cpu[0]
            else round(100 * (1 - (idle - self.previous_cpu[1]) / (totals - self.previous_cpu[0])), 1)
        )
        self.previous_cpu = (totals, idle)
        backup_times = []
        for file in self.directory.parent.joinpath("backups").glob("workbench-*.json"):
            try:
                evidence = json.loads(file.read_text())
                dump = Path(evidence["backup_file"])
                if (
                    dump.is_file()
                    and dump.stat().st_size > 0
                    and evidence["status"] in {"backup_completed", "restore_verified"}
                ):
                    backup_times.append(file.stat().st_mtime)
            except (OSError, ValueError, KeyError):
                continue
        metrics["backup_age_hours"] = round((now - max(backup_times)) / 3600, 2) if backup_times else None
        conditions = evaluate(metrics, business)
        for row in self.db.execute("SELECT tenant,count(*) AS failures FROM logs WHERE ts>? AND json_extract(payload,'$.status_code')>=500 GROUP BY tenant", (now-300,)):
            if row["failures"] >= 3:
                conditions.append({"rule":"http_error_burst", "severity":"warning", "summary":"最近 5 分钟服务错误达到告警阈值", "value":row["failures"], "tenant":row["tenant"]})
        self.record_alerts(conditions, now)
        self.db.execute("DELETE FROM logs WHERE ts<?", (now - 7 * 86400,))
        self.db.execute("DELETE FROM alert_events WHERE ts<?", (now - 30 * 86400,))
        self.db.execute(
            "DELETE FROM alerts WHERE json_extract(payload,'$.status')='resolved' AND json_extract(payload,'$.resolved_at')<?",
            (now - 30 * 86400,),
        )
        self.db.commit()
        logs = [
            json.loads(row["payload"])
            for row in self.db.execute("SELECT payload FROM logs ORDER BY ts DESC LIMIT 1500")
        ]
        alerts = [
            json.loads(row["payload"])
            for row in self.db.execute(
                "SELECT payload FROM alerts ORDER BY json_extract(payload,'$.last_seen') DESC LIMIT 500"
            )
        ]
        alert_events = [
            json.loads(row["payload"])
            for row in self.db.execute("SELECT payload FROM alert_events ORDER BY ts DESC LIMIT 500")
        ]
        snapshot = {
            "generated_at": now,
            "metrics": metrics,
            "alerts": alerts,
            "alert_events": alert_events,
            "logs": logs,
        }
        target = self.directory / "snapshot.json"
        temporary = self.directory / "snapshot.tmp"
        temporary.write_text(json.dumps(snapshot, ensure_ascii=False), encoding="utf-8")
        os.chmod(temporary, 0o640)
        if os.geteuid() == 0:
            os.chown(temporary, 0, 10001)
        temporary.replace(target)


if __name__ == "__main__":
    os.umask(0o027)
    collector = Collector()
    while True:
        try:
            collector.collect()
        except Exception as error:
            # No exception message/body is logged; systemd restarts on unexpected exit.
            print(json.dumps({"event": "collector_error", "error_code": type(error).__name__}), flush=True)
        time.sleep(INTERVAL)
