SCHEMA = """
CREATE TABLE IF NOT EXISTS wb_assets (
 id TEXT PRIMARY KEY, tenant TEXT NOT NULL, owner TEXT NOT NULL, name TEXT NOT NULL,
 path TEXT NOT NULL, sha256 TEXT NOT NULL, size INTEGER NOT NULL,
 profile TEXT NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS ix_wb_assets_owner ON wb_assets(tenant,owner);
CREATE TABLE IF NOT EXISTS wb_outputs (
 id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(id), name TEXT NOT NULL,
 path TEXT NOT NULL, mime TEXT NOT NULL, sha256 TEXT NOT NULL, size INTEGER NOT NULL,
 validation TEXT NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS ix_wb_outputs_run ON wb_outputs(run_id);
CREATE UNIQUE INDEX IF NOT EXISTS ix_wb_outputs_name ON wb_outputs(run_id,name);
"""


def migrate_postgres(db):
    for statement in SCHEMA.split(";"):
        if statement.strip():
            db.execute(statement)
    for table in ("wb_assets", "wb_outputs"):
        db.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        db.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        db.execute(f"DROP POLICY IF EXISTS worker_access ON {table}")
        db.execute(f"CREATE POLICY worker_access ON {table} TO agent_worker USING(true) WITH CHECK(true)")
        predicate = (
            "tenant=current_setting('app.tenant',true) AND (current_setting('app.visibility',true)='all' "
            "OR owner=current_setting('app.actor',true))"
            if table == "wb_assets"
            else "EXISTS(SELECT 1 FROM runs WHERE runs.id=run_id)"
        )
        db.execute(f"DROP POLICY IF EXISTS tenant_access ON {table}")
        db.execute(
            f"CREATE POLICY tenant_access ON {table} TO agent_api USING({predicate}) WITH CHECK({predicate})"
        )
        db.execute(f"GRANT SELECT,INSERT ON {table} TO agent_api")
        db.execute(f"GRANT SELECT,INSERT,UPDATE,DELETE ON {table} TO agent_worker")
