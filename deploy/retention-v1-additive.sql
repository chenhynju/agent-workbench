-- Reviewable, transactional retention-only migration. Not automatically executed.
-- Prerequisites: existing agent_data runs/dataset tables and agent_api/agent_worker roles.
-- No ML tables, existing business rows, passwords or role attributes are changed.
BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '30s';
SET LOCAL search_path = agent_data, public;

CREATE TABLE IF NOT EXISTS wb_retention_policies (
 id TEXT PRIMARY KEY, version_id TEXT NOT NULL, tenant TEXT NOT NULL, owner TEXT NOT NULL,
 revision INTEGER NOT NULL, payload TEXT NOT NULL, payload_hash TEXT NOT NULL,
 created TEXT DEFAULT (CURRENT_TIMESTAMP::text), UNIQUE(version_id,revision),
 FOREIGN KEY(version_id,tenant,owner) REFERENCES wb_dataset_versions(id,tenant,owner)
);
CREATE TABLE IF NOT EXISTS wb_retention_schema_meta (id INTEGER PRIMARY KEY, version INTEGER NOT NULL);
INSERT INTO wb_retention_schema_meta(id,version) VALUES(1,1) ON CONFLICT(id) DO NOTHING;
CREATE TABLE IF NOT EXISTS wb_retention_files (
 id TEXT PRIMARY KEY, version_id TEXT NOT NULL, tenant TEXT NOT NULL, owner TEXT NOT NULL,
 job_id TEXT, kind TEXT NOT NULL, path TEXT NOT NULL, sha256 TEXT NOT NULL, size INTEGER NOT NULL,
 status TEXT NOT NULL DEFAULT 'registered', created TEXT DEFAULT (CURRENT_TIMESTAMP::text),
 UNIQUE(version_id,path),
 FOREIGN KEY(version_id,tenant,owner) REFERENCES wb_dataset_versions(id,tenant,owner)
);
CREATE TABLE IF NOT EXISTS wb_asset_disposals (
 asset_id TEXT PRIMARY KEY, version_id TEXT NOT NULL, tenant TEXT NOT NULL, owner TEXT NOT NULL,
 path TEXT NOT NULL, sha256 TEXT NOT NULL, size INTEGER NOT NULL, status TEXT NOT NULL,
 created TEXT DEFAULT (CURRENT_TIMESTAMP::text),
 FOREIGN KEY(version_id,tenant,owner) REFERENCES wb_dataset_versions(id,tenant,owner)
);

ALTER TABLE wb_retention_policies ENABLE ROW LEVEL SECURITY;
ALTER TABLE wb_retention_policies FORCE ROW LEVEL SECURITY;
ALTER TABLE wb_retention_files ENABLE ROW LEVEL SECURITY;
ALTER TABLE wb_retention_files FORCE ROW LEVEL SECURITY;
ALTER TABLE wb_asset_disposals ENABLE ROW LEVEL SECURITY;
ALTER TABLE wb_asset_disposals FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS worker_access ON wb_retention_policies;
CREATE POLICY worker_access ON wb_retention_policies TO agent_worker USING(true) WITH CHECK(true);
DROP POLICY IF EXISTS worker_access ON wb_retention_files;
CREATE POLICY worker_access ON wb_retention_files TO agent_worker USING(true) WITH CHECK(true);
DROP POLICY IF EXISTS worker_access ON wb_asset_disposals;
CREATE POLICY worker_access ON wb_asset_disposals TO agent_worker USING(true) WITH CHECK(true);

DROP POLICY IF EXISTS tenant_access ON wb_retention_policies;
CREATE POLICY tenant_access ON wb_retention_policies TO agent_api
 USING(tenant=current_setting('app.tenant',true)
 AND (current_setting('app.visibility',true)='all' OR owner=current_setting('app.actor',true))
 AND EXISTS(SELECT 1 FROM wb_dataset_versions d WHERE d.id=version_id AND d.tenant=wb_retention_policies.tenant AND d.owner=wb_retention_policies.owner))
 WITH CHECK(tenant=current_setting('app.tenant',true)
 AND (current_setting('app.visibility',true)='all' OR owner=current_setting('app.actor',true))
 AND EXISTS(SELECT 1 FROM wb_dataset_versions d WHERE d.id=version_id AND d.tenant=wb_retention_policies.tenant AND d.owner=wb_retention_policies.owner));
DROP POLICY IF EXISTS tenant_access ON wb_retention_files;
CREATE POLICY tenant_access ON wb_retention_files TO agent_api
 USING(tenant=current_setting('app.tenant',true)
 AND (current_setting('app.visibility',true)='all' OR owner=current_setting('app.actor',true))
 AND EXISTS(SELECT 1 FROM wb_dataset_versions d WHERE d.id=version_id AND d.tenant=wb_retention_files.tenant AND d.owner=wb_retention_files.owner));
DROP POLICY IF EXISTS tenant_access ON wb_asset_disposals;
CREATE POLICY tenant_access ON wb_asset_disposals TO agent_api
 USING(tenant=current_setting('app.tenant',true)
 AND (current_setting('app.visibility',true)='all' OR owner=current_setting('app.actor',true))
 AND EXISTS(SELECT 1 FROM wb_dataset_versions d WHERE d.id=version_id AND d.tenant=wb_asset_disposals.tenant AND d.owner=wb_asset_disposals.owner));

GRANT SELECT,INSERT ON wb_retention_policies TO agent_api,agent_worker;
GRANT SELECT ON wb_retention_files,wb_asset_disposals,wb_retention_schema_meta TO agent_api;
GRANT SELECT,INSERT,UPDATE ON wb_retention_files,wb_asset_disposals TO agent_worker;
GRANT SELECT ON wb_retention_schema_meta TO agent_worker;
COMMIT;
