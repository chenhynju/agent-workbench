"""Explicit isolated execution-database migration; credentials only via environment."""

import os

import psycopg
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg import sql
from psycopg.rows import dict_row

from app.store import SCHEMA


def migrate():
    with psycopg.connect(os.environ["AGENT_DATABASE_ADMIN_URL"], autocommit=True, row_factory=dict_row) as db:
        db.execute("SELECT pg_advisory_lock(728105)")
        try:
            for name, secret_env in (
                ("agent_api", "AGENT_API_DB_PASSWORD"),
                ("agent_worker", "AGENT_WORKER_DB_PASSWORD"),
            ):
                password = os.environ[secret_env]
                if len(password) < 24:
                    raise RuntimeError(
                        "Execution database role passwords must contain at least 24 characters"
                    )
                if not db.execute("SELECT 1 FROM pg_roles WHERE rolname=%s", (name,)).fetchone():
                    db.execute(
                        sql.SQL("CREATE ROLE {} LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD {}").format(
                            sql.Identifier(name), sql.Literal(password)
                        )
                    )
                # Existing roles never have their passwords silently rotated on a migration.
            db.execute("CREATE SCHEMA IF NOT EXISTS agent_data")
            db.execute("CREATE SCHEMA IF NOT EXISTS agent_checkpoints AUTHORIZATION agent_worker")
            db.execute("SET search_path=agent_data")
            from app.workbench.schema import migrate_postgres as migrate_workbench
            schema = SCHEMA.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "BIGSERIAL PRIMARY KEY").replace(
                " REAL", " DOUBLE PRECISION"
            )
            schema = schema.replace(
                "created TEXT DEFAULT CURRENT_TIMESTAMP", "created TEXT DEFAULT (CURRENT_TIMESTAMP::text)"
            )
            for statement in schema.split(";"):
                if statement.strip():
                    db.execute(statement)
            db.execute("ALTER TABLE search_calls ADD COLUMN IF NOT EXISTS error_code TEXT")
            db.execute("ALTER TABLE search_calls ADD COLUMN IF NOT EXISTS completed DOUBLE PRECISION")
            db.execute("ALTER TABLE search_calls ADD COLUMN IF NOT EXISTS duration_ms INTEGER")
            db.execute("ALTER TABLE runs ALTER COLUMN lease_until TYPE DOUBLE PRECISION")
            db.execute("ALTER TABLE worker_state ALTER COLUMN heartbeat TYPE DOUBLE PRECISION")
            db.execute("ALTER TABLE model_calls ALTER COLUMN created TYPE DOUBLE PRECISION")
            db.execute(
                "CREATE TABLE IF NOT EXISTS schema_version (id INTEGER PRIMARY KEY,version INTEGER NOT NULL)"
            )
            db.execute("GRANT USAGE ON SCHEMA agent_data TO agent_api,agent_worker")
            db.execute("GRANT SELECT,INSERT,UPDATE,DELETE ON ALL TABLES IN SCHEMA agent_data TO agent_worker")
            db.execute("GRANT SELECT,INSERT,UPDATE ON runs TO agent_api")
            db.execute("REVOKE UPDATE ON events FROM agent_api")
            db.execute("GRANT SELECT,INSERT ON events TO agent_api")
            db.execute("GRANT SELECT ON model_calls,search_calls,worker_state,schema_version TO agent_api")
            db.execute("GRANT SELECT,INSERT,DELETE ON request_nonces TO agent_api")
            db.execute("GRANT USAGE,SELECT ON ALL SEQUENCES IN SCHEMA agent_data TO agent_api,agent_worker")
            migrate_workbench(db)
            from app.workbench.data.schema import migrate_postgres as migrate_data
            migrate_data(db)
            from app.workbench.ml.schema import migrate_postgres as migrate_ml
            migrate_ml(db)
            for table in ("runs", "events", "model_calls", "search_calls"):
                db.execute(sql.SQL("ALTER TABLE {} ENABLE ROW LEVEL SECURITY").format(sql.Identifier(table)))
                db.execute(sql.SQL("ALTER TABLE {} FORCE ROW LEVEL SECURITY").format(sql.Identifier(table)))
                db.execute(sql.SQL("DROP POLICY IF EXISTS worker_access ON {}").format(sql.Identifier(table)))
                db.execute(
                    sql.SQL(
                        "CREATE POLICY worker_access ON {} TO agent_worker USING(true) WITH CHECK(true)"
                    ).format(sql.Identifier(table))
                )
                db.execute(sql.SQL("DROP POLICY IF EXISTS tenant_access ON {}").format(sql.Identifier(table)))
                predicate = (
                    "tenant=current_setting('app.tenant',true) AND (current_setting('app.visibility',true)='all' OR requester=current_setting('app.actor',true))"
                    if table == "runs"
                    else "EXISTS(SELECT 1 FROM runs WHERE runs.id=run_id)"
                )
                db.execute(
                    sql.SQL(
                        "CREATE POLICY tenant_access ON {} TO agent_api USING ({}) WITH CHECK ({})"
                    ).format(sql.Identifier(table), sql.SQL(predicate), sql.SQL(predicate))
                )
            db.execute(
                "CREATE OR REPLACE FUNCTION agent_data.active_run_count() RETURNS BIGINT LANGUAGE sql SECURITY DEFINER SET search_path=agent_data AS 'SELECT count(*) FROM runs WHERE tenant=current_setting(''app.tenant'',true) AND status IN (''queued'',''running'',''resume'')'"
            )
            db.execute("ALTER FUNCTION agent_data.active_run_count() OWNER TO agent_worker")
            db.execute("REVOKE ALL ON FUNCTION agent_data.active_run_count() FROM PUBLIC")
            db.execute("GRANT EXECUTE ON FUNCTION agent_data.active_run_count() TO agent_api")
            if not db.execute("SELECT 1 FROM pg_roles WHERE rolname='agent_monitor'").fetchone():
                db.execute("CREATE ROLE agent_monitor LOGIN NOSUPERUSER NOBYPASSRLS NOINHERIT")
            db.execute("GRANT USAGE ON SCHEMA agent_data TO agent_monitor")
            db.execute("REVOKE ALL ON runs,model_calls,search_calls,worker_state FROM agent_monitor")
            db.execute("GRANT SELECT(id,tenant,requester,status,error,created) ON runs TO agent_monitor")
            db.execute(
                "GRANT SELECT(run_id,tenant,status,error_code,usage_known,created) ON model_calls TO agent_monitor"
            )
            db.execute(
                "GRANT SELECT(run_id,tenant,status,error_code,created) ON search_calls TO agent_monitor"
            )
            db.execute("GRANT SELECT ON worker_state TO agent_monitor")
            for table in ("runs", "model_calls", "search_calls"):
                db.execute(
                    sql.SQL("DROP POLICY IF EXISTS monitoring_read ON {}").format(sql.Identifier(table))
                )
                db.execute(
                    sql.SQL(
                        "CREATE POLICY monitoring_read ON {} FOR SELECT TO agent_monitor USING(true)"
                    ).format(sql.Identifier(table))
                )
            db.execute("SET ROLE agent_worker")
            db.execute("SET search_path=agent_checkpoints")
            try:
                PostgresSaver(db).setup()
            finally:
                db.execute("RESET ROLE")
                db.execute("SET search_path=agent_data")
            db.execute("INSERT INTO schema_version VALUES(1,4) ON CONFLICT(id) DO UPDATE SET version=4")
            print("Execution schema v4 migrated; API and Worker roles are separate; tenant tables FORCE RLS.")
        finally:
            db.execute("SELECT pg_advisory_unlock(728105)")


if __name__ == "__main__":
    migrate()
