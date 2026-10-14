SCHEMA = """
CREATE TABLE IF NOT EXISTS wb_data_plans (
 run_id TEXT PRIMARY KEY REFERENCES runs(id), tenant TEXT NOT NULL, owner TEXT NOT NULL,
 payload TEXT NOT NULL, payload_hash TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 1,
 status TEXT NOT NULL DEFAULT 'draft', confirmed_hash TEXT, expires REAL NOT NULL,
 created TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS wb_dataset_versions (
 id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(id), tenant TEXT NOT NULL, owner TEXT NOT NULL,
 content_hash TEXT NOT NULL, manifest TEXT NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP,
 UNIQUE(run_id,content_hash)
);
CREATE INDEX IF NOT EXISTS ix_data_plan_owner ON wb_data_plans(tenant,owner);
CREATE INDEX IF NOT EXISTS ix_dataset_owner ON wb_dataset_versions(tenant,owner);
CREATE UNIQUE INDEX IF NOT EXISTS ix_dataset_parent_identity ON wb_dataset_versions(id,tenant,owner);
CREATE TABLE IF NOT EXISTS wb_dataset_schemas (
 id TEXT PRIMARY KEY, version_id TEXT NOT NULL, tenant TEXT NOT NULL, owner TEXT NOT NULL,
 schema_version INTEGER NOT NULL, payload TEXT NOT NULL, schema_hash TEXT NOT NULL,
 source_hash TEXT NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP,
 UNIQUE(version_id,schema_version),
 FOREIGN KEY(version_id,tenant,owner) REFERENCES wb_dataset_versions(id,tenant,owner)
);
CREATE TABLE IF NOT EXISTS wb_data_governance_revisions (
 id TEXT PRIMARY KEY, version_id TEXT NOT NULL, tenant TEXT NOT NULL, owner TEXT NOT NULL,
 revision INTEGER NOT NULL, payload TEXT NOT NULL, payload_hash TEXT NOT NULL,
 expires_at REAL NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP,
 UNIQUE(version_id,revision),
 FOREIGN KEY(version_id,tenant,owner) REFERENCES wb_dataset_versions(id,tenant,owner)
);
CREATE TABLE IF NOT EXISTS wb_retention_policies (
 id TEXT PRIMARY KEY, version_id TEXT NOT NULL, tenant TEXT NOT NULL, owner TEXT NOT NULL,
 revision INTEGER NOT NULL, payload TEXT NOT NULL, payload_hash TEXT NOT NULL,
 created TEXT DEFAULT CURRENT_TIMESTAMP, UNIQUE(version_id,revision),
 FOREIGN KEY(version_id,tenant,owner) REFERENCES wb_dataset_versions(id,tenant,owner)
);
CREATE TABLE IF NOT EXISTS wb_retention_schema_meta (id INTEGER PRIMARY KEY, version INTEGER NOT NULL);
INSERT INTO wb_retention_schema_meta(id,version) VALUES(1,1) ON CONFLICT(id) DO NOTHING;
CREATE TABLE IF NOT EXISTS wb_retention_files (
 id TEXT PRIMARY KEY, version_id TEXT NOT NULL, tenant TEXT NOT NULL, owner TEXT NOT NULL,
 job_id TEXT, kind TEXT NOT NULL, path TEXT NOT NULL, sha256 TEXT NOT NULL, size INTEGER NOT NULL,
 status TEXT NOT NULL DEFAULT 'registered', created TEXT DEFAULT CURRENT_TIMESTAMP,
 UNIQUE(version_id,path),
 FOREIGN KEY(version_id,tenant,owner) REFERENCES wb_dataset_versions(id,tenant,owner)
);
CREATE TABLE IF NOT EXISTS wb_asset_disposals (
 asset_id TEXT PRIMARY KEY, version_id TEXT NOT NULL, tenant TEXT NOT NULL, owner TEXT NOT NULL,
 path TEXT NOT NULL, sha256 TEXT NOT NULL, size INTEGER NOT NULL, status TEXT NOT NULL,
 created TEXT DEFAULT CURRENT_TIMESTAMP,
 FOREIGN KEY(version_id,tenant,owner) REFERENCES wb_dataset_versions(id,tenant,owner)
);
"""


def migrate_postgres(db):
    schema = SCHEMA.replace(" REAL", " DOUBLE PRECISION").replace(
        "created TEXT DEFAULT CURRENT_TIMESTAMP", "created TEXT DEFAULT (CURRENT_TIMESTAMP::text)"
    )
    for statement in schema.split(";"):
        if statement.strip():
            db.execute(statement)
    for table in ("wb_data_plans", "wb_dataset_versions", "wb_dataset_schemas", "wb_data_governance_revisions",
                  "wb_retention_policies", "wb_retention_files", "wb_asset_disposals"):
        db.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        db.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        db.execute(f"DROP POLICY IF EXISTS worker_access ON {table}")
        db.execute(f"CREATE POLICY worker_access ON {table} TO agent_worker USING(true) WITH CHECK(true)")
        parent = (f"EXISTS(SELECT 1 FROM runs WHERE runs.id=run_id AND runs.tenant={table}.tenant)"
                  if table in {"wb_data_plans", "wb_dataset_versions"}
                  else f"EXISTS(SELECT 1 FROM wb_dataset_versions d WHERE d.id=version_id AND d.tenant={table}.tenant AND d.owner={table}.owner)")
        predicate = f"tenant=current_setting('app.tenant',true) AND (current_setting('app.visibility',true)='all' OR owner=current_setting('app.actor',true)) AND {parent}"
        db.execute(f"DROP POLICY IF EXISTS tenant_access ON {table}")
        db.execute(
            f"CREATE POLICY tenant_access ON {table} TO agent_api USING({predicate}) WITH CHECK({predicate})"
        )
        if table in {"wb_retention_files", "wb_asset_disposals"}:
            db.execute(f"GRANT SELECT ON {table} TO agent_api")
            db.execute(f"GRANT SELECT,INSERT,UPDATE ON {table} TO agent_worker")
        elif table in {"wb_dataset_schemas", "wb_data_governance_revisions", "wb_retention_policies"}:
            db.execute(f"GRANT SELECT,INSERT ON {table} TO agent_api,agent_worker")
        else:
            db.execute(f"GRANT SELECT,INSERT,UPDATE ON {table} TO agent_api,agent_worker")
    db.execute("GRANT SELECT ON wb_retention_schema_meta TO agent_api,agent_worker")
