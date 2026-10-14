"""Incremental experiment-plan persistence. No training in the Office worker."""

SCHEMA = """
CREATE TABLE IF NOT EXISTS wb_ml_plans (
 id TEXT PRIMARY KEY, version_id TEXT NOT NULL, tenant TEXT NOT NULL, owner TEXT NOT NULL,
 revision INTEGER NOT NULL, payload TEXT NOT NULL, plan_hash TEXT NOT NULL,
 status TEXT NOT NULL, confirmed_hash TEXT, expires_at REAL NOT NULL,
 request_key TEXT NOT NULL, request_hash TEXT NOT NULL,
 created TEXT DEFAULT CURRENT_TIMESTAMP,
 UNIQUE(tenant,request_key),
 FOREIGN KEY(version_id,tenant,owner) REFERENCES wb_dataset_versions(id,tenant,owner)
);
CREATE UNIQUE INDEX IF NOT EXISTS ix_ml_plan_parent_identity ON wb_ml_plans(id,tenant,owner);
CREATE TABLE IF NOT EXISTS wb_ml_plan_revisions (
 id TEXT PRIMARY KEY, plan_id TEXT NOT NULL,
 tenant TEXT NOT NULL, owner TEXT NOT NULL, revision INTEGER NOT NULL,
 payload TEXT NOT NULL, plan_hash TEXT NOT NULL, action TEXT NOT NULL,
 created TEXT DEFAULT CURRENT_TIMESTAMP, UNIQUE(plan_id,revision),
 FOREIGN KEY(plan_id,tenant,owner) REFERENCES wb_ml_plans(id,tenant,owner)
);
CREATE TABLE IF NOT EXISTS wb_ml_schema_meta (id INTEGER PRIMARY KEY, version INTEGER NOT NULL);
INSERT INTO wb_ml_schema_meta(id,version) VALUES(1,1) ON CONFLICT(id) DO NOTHING;
CREATE TABLE IF NOT EXISTS wb_ml_proposals (
 id TEXT PRIMARY KEY, version_id TEXT NOT NULL, tenant TEXT NOT NULL, owner TEXT NOT NULL,
 request_key TEXT NOT NULL, request_hash TEXT NOT NULL, goal TEXT NOT NULL,
 status TEXT NOT NULL, routing TEXT NOT NULL, result TEXT, error_code TEXT,
 kind TEXT NOT NULL DEFAULT 'plan', parent_job_id TEXT, governance_hash TEXT,
 lease_owner TEXT, lease_until REAL, fencing INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL,
 UNIQUE(tenant,request_key),
 FOREIGN KEY(version_id,tenant,owner) REFERENCES wb_dataset_versions(id,tenant,owner)
);
CREATE TABLE IF NOT EXISTS wb_ml_jobs (
 id TEXT PRIMARY KEY, plan_id TEXT NOT NULL, tenant TEXT NOT NULL, owner TEXT NOT NULL,
 request_key TEXT NOT NULL, request_hash TEXT NOT NULL, status TEXT NOT NULL,
 phase TEXT NOT NULL, plan_hash TEXT NOT NULL, split_hash TEXT NOT NULL,
 input_ref TEXT NOT NULL, input_hash TEXT NOT NULL, result TEXT,
 lease_owner TEXT, lease_until REAL, fencing INTEGER NOT NULL DEFAULT 0,
 attempt INTEGER NOT NULL DEFAULT 0, reserved_seconds INTEGER NOT NULL,
 charged_seconds INTEGER, container_id TEXT, error_code TEXT,
 disk_reserved_bytes INTEGER NOT NULL DEFAULT 64000000,
 created_at REAL NOT NULL, updated_at REAL NOT NULL,
 UNIQUE(tenant,request_key),
 FOREIGN KEY(plan_id,tenant,owner) REFERENCES wb_ml_plans(id,tenant,owner)
);
CREATE UNIQUE INDEX IF NOT EXISTS ix_ml_job_parent_identity ON wb_ml_jobs(id,tenant,owner);
CREATE INDEX IF NOT EXISTS ix_ml_job_queue ON wb_ml_jobs(status,created_at);
CREATE TABLE IF NOT EXISTS wb_ml_cpu_ledger (
 job_id TEXT PRIMARY KEY, tenant TEXT NOT NULL, owner TEXT NOT NULL,
 period TEXT NOT NULL, reserved_seconds INTEGER NOT NULL, charged_seconds INTEGER,
 status TEXT NOT NULL, created_at REAL NOT NULL,
 FOREIGN KEY(job_id,tenant,owner) REFERENCES wb_ml_jobs(id,tenant,owner)
);
CREATE INDEX IF NOT EXISTS ix_ml_cpu_period ON wb_ml_cpu_ledger(tenant,period);
CREATE TABLE IF NOT EXISTS wb_ml_job_events (
 id TEXT PRIMARY KEY, job_id TEXT NOT NULL, tenant TEXT NOT NULL, owner TEXT NOT NULL,
 fencing INTEGER NOT NULL, kind TEXT NOT NULL, detail TEXT NOT NULL, created_at REAL NOT NULL,
 FOREIGN KEY(job_id,tenant,owner) REFERENCES wb_ml_jobs(id,tenant,owner)
);
CREATE TABLE IF NOT EXISTS wb_ml_job_sources (
 job_id TEXT NOT NULL, version_id TEXT NOT NULL, tenant TEXT NOT NULL, owner TEXT NOT NULL,
 governance_hash TEXT NOT NULL, PRIMARY KEY(job_id,version_id),
 FOREIGN KEY(job_id,tenant,owner) REFERENCES wb_ml_jobs(id,tenant,owner),
 FOREIGN KEY(version_id,tenant,owner) REFERENCES wb_dataset_versions(id,tenant,owner)
);
"""


def migrate_postgres(db):
    for statement in SCHEMA.replace(" REAL", " DOUBLE PRECISION").replace(
        "created TEXT DEFAULT CURRENT_TIMESTAMP", "created TEXT DEFAULT (CURRENT_TIMESTAMP::text)"
    ).split(";"):
        if statement.strip():
            db.execute(statement)
    db.execute("ALTER TABLE wb_ml_proposals ADD COLUMN IF NOT EXISTS kind TEXT NOT NULL DEFAULT 'plan'")
    db.execute("ALTER TABLE wb_ml_proposals ADD COLUMN IF NOT EXISTS parent_job_id TEXT")
    db.execute("ALTER TABLE wb_ml_proposals ADD COLUMN IF NOT EXISTS governance_hash TEXT")
    db.execute("ALTER TABLE wb_ml_jobs ADD COLUMN IF NOT EXISTS disk_reserved_bytes INTEGER NOT NULL DEFAULT 64000000")
    db.execute("UPDATE wb_ml_schema_meta SET version=3 WHERE id=1")
    for table in ("wb_ml_plans", "wb_ml_proposals", "wb_ml_plan_revisions", "wb_ml_jobs", "wb_ml_cpu_ledger", "wb_ml_job_events", "wb_ml_job_sources"):
        db.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        db.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        if table in {"wb_ml_plans", "wb_ml_proposals"}:
            parent = f"EXISTS(SELECT 1 FROM wb_dataset_versions d WHERE d.id=version_id AND d.tenant={table}.tenant AND d.owner={table}.owner)"
        elif table in {"wb_ml_plan_revisions", "wb_ml_jobs"}:
            parent = f"EXISTS(SELECT 1 FROM wb_ml_plans p WHERE p.id=plan_id AND p.tenant={table}.tenant AND p.owner={table}.owner)"
        else:
            parent = f"EXISTS(SELECT 1 FROM wb_ml_jobs j WHERE j.id=job_id AND j.tenant={table}.tenant AND j.owner={table}.owner)"
        predicate = f"tenant=current_setting('app.tenant',true) AND (current_setting('app.visibility',true)='all' OR owner=current_setting('app.actor',true)) AND {parent}"
        db.execute(f"DROP POLICY IF EXISTS tenant_access ON {table}")
        db.execute(f"CREATE POLICY tenant_access ON {table} TO agent_api USING({predicate}) WITH CHECK({predicate})")
        db.execute(f"DROP POLICY IF EXISTS worker_access ON {table}")
        db.execute(f"CREATE POLICY worker_access ON {table} TO agent_worker USING(true) WITH CHECK(true)")
        db.execute(f"GRANT SELECT,INSERT ON {table} TO agent_api,agent_worker")
        if table in {"wb_ml_plans", "wb_ml_proposals", "wb_ml_jobs", "wb_ml_cpu_ledger"}:
            db.execute(f"GRANT UPDATE ON {table} TO agent_api,agent_worker")
    db.execute("GRANT SELECT ON wb_ml_schema_meta TO agent_api,agent_worker")
    for table in ("model_calls", "events"):
        db.execute(f"DROP POLICY IF EXISTS ml_proposal_access ON {table}")
        db.execute(f"CREATE POLICY ml_proposal_access ON {table} TO agent_api USING(EXISTS(SELECT 1 FROM wb_ml_proposals p WHERE p.id=run_id))")


def migrate_sqlite(db):
    db.executescript(SCHEMA)
    columns = {r["name"] for r in db.execute("PRAGMA table_info(wb_ml_proposals)")}
    for name, declaration in (("kind", "TEXT NOT NULL DEFAULT 'plan'"), ("parent_job_id", "TEXT"), ("governance_hash", "TEXT")):
        if name not in columns:
            db.execute(f"ALTER TABLE wb_ml_proposals ADD COLUMN {name} {declaration}")
    job_columns = {r["name"] for r in db.execute("PRAGMA table_info(wb_ml_jobs)")}
    if "disk_reserved_bytes" not in job_columns:
        db.execute("ALTER TABLE wb_ml_jobs ADD COLUMN disk_reserved_bytes INTEGER NOT NULL DEFAULT 64000000")
    db.execute("UPDATE wb_ml_schema_meta SET version=3 WHERE id=1")
