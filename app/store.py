import json
import os

from app.db import connection, postgres_enabled

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
  id TEXT PRIMARY KEY, tenant TEXT NOT NULL, request_key TEXT NOT NULL,
  input TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'queued', result TEXT,
  decision INTEGER, error TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP,
  requester TEXT NOT NULL DEFAULT 'local-operator', mode TEXT NOT NULL DEFAULT 'demo',
  routing TEXT, lease_owner TEXT, lease_until REAL, workflow_version INTEGER NOT NULL DEFAULT 1,
  UNIQUE(tenant, request_key)
);
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL,
  stage TEXT NOT NULL, detail TEXT NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS request_nonces (nonce TEXT PRIMARY KEY, expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS worker_state (id TEXT PRIMARY KEY, heartbeat REAL NOT NULL);
CREATE TABLE IF NOT EXISTS model_calls (
  id TEXT PRIMARY KEY, run_id TEXT NOT NULL, tenant TEXT NOT NULL, month TEXT NOT NULL,
  stage TEXT NOT NULL, provider TEXT NOT NULL, model TEXT NOT NULL, status TEXT NOT NULL,
  reserved_input INTEGER NOT NULL, reserved_output INTEGER NOT NULL,
  charged_tokens INTEGER NOT NULL, charged_micro_usd INTEGER,
  input_tokens INTEGER, output_tokens INTEGER, usage_known INTEGER NOT NULL DEFAULT 0,
  error_code TEXT, duration_ms INTEGER, created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS search_calls (
  run_id TEXT PRIMARY KEY, tenant TEXT NOT NULL, month TEXT NOT NULL,
  status TEXT NOT NULL, evidence TEXT, credits INTEGER, created REAL NOT NULL,
  error_code TEXT, completed REAL, duration_ms INTEGER
);
CREATE INDEX IF NOT EXISTS ix_search_tenant ON search_calls(tenant,month);
CREATE INDEX IF NOT EXISTS ix_runs_queue ON runs(status,created);
CREATE INDEX IF NOT EXISTS ix_runs_tenant ON runs(tenant,created);
CREATE INDEX IF NOT EXISTS ix_events_run ON events(run_id,id);
CREATE INDEX IF NOT EXISTS ix_calls_tenant_month ON model_calls(tenant,month);
CREATE INDEX IF NOT EXISTS ix_calls_run ON model_calls(run_id);
CREATE INDEX IF NOT EXISTS ix_nonce_expiry ON request_nonces(expires);
"""


def init():
    if postgres_enabled():
        # Schema upgrades run separately with an administrator, never at API startup.
        with connection() as db:
            version = db.execute("SELECT version FROM schema_version WHERE id=1").fetchone()
            if not version or version["version"] != 4:
                raise RuntimeError("Execution database migration required")
            role = db.execute(
                "SELECT rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user"
            ).fetchone()
            if role["rolsuper"] or role["rolbypassrls"]:
                raise RuntimeError("Execution runtime must use a non-bypass database role")
        return
    if os.getenv("APP_ENV") == "production":
        raise RuntimeError("Production requires PostgreSQL execution storage")
    with connection() as db:
        db.executescript(SCHEMA)
        from app.workbench.schema import SCHEMA as workbench_schema
        db.executescript(workbench_schema)
        from app.workbench.data.schema import SCHEMA as data_schema
        db.executescript(data_schema)
        from app.workbench.ml.schema import migrate_sqlite
        migrate_sqlite(db)
        search_columns = {r["name"] for r in db.execute("PRAGMA table_info(search_calls)")}
        for name, declaration in [("error_code", "TEXT"), ("completed", "REAL"), ("duration_ms", "INTEGER")]:
            if name not in search_columns:
                db.execute(f"ALTER TABLE search_calls ADD COLUMN {name} {declaration}")
        columns = {r["name"] for r in db.execute("PRAGMA table_info(runs)")}
        for name, declaration in [
            ("requester", "TEXT NOT NULL DEFAULT 'local-operator'"),
            ("mode", "TEXT NOT NULL DEFAULT 'demo'"),
            ("routing", "TEXT"),
            ("lease_owner", "TEXT"),
            ("lease_until", "REAL"),
            ("workflow_version", "INTEGER NOT NULL DEFAULT 1"),
        ]:
            if name not in columns:
                db.execute(f"ALTER TABLE runs ADD COLUMN {name} {declaration}")


def event(run_id, stage, detail):
    with connection() as db:
        db.execute(
            "INSERT INTO events(run_id,stage,detail) VALUES(?,?,?)",
            (run_id, stage, json.dumps(detail, ensure_ascii=False)),
        )
    from app.telemetry import emit
    from app.usage import call_context

    emit("workflow_event", actor=call_context.get().get("actor"), run_id=run_id, tenant=call_context.get().get("tenant"), stage=stage)
