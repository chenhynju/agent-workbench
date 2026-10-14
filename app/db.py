import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path


def postgres_enabled():
    return bool(os.getenv("AGENT_DATABASE_URL"))


class Row(dict):
    def __getitem__(self, key):
        return list(self.values())[key] if isinstance(key, int) else super().__getitem__(key)


def row_factory(cursor):
    names = [column.name for column in cursor.description] if cursor.description else []
    return lambda values: Row(zip(names, values))


class PostgresDB:
    def __init__(self, raw):
        self.raw = raw

    def execute(self, sql, params=()):
        if sql == "BEGIN IMMEDIATE":
            # Short critical sections only; never held across network calls.
            return self.raw.execute("SELECT pg_advisory_xact_lock(728104)")
        sql = sql.replace("json_extract(input,'$.topic')", "(input::jsonb->>'topic')")
        if "INSERT OR IGNORE" in sql:
            sql = sql.replace("INSERT OR IGNORE", "INSERT") + " ON CONFLICT DO NOTHING"
        return self.raw.execute(sql.replace("?", "%s"), params)


@contextmanager
def connection(principal=None):
    if postgres_enabled():
        import psycopg

        with psycopg.connect(
            os.environ["AGENT_DATABASE_URL"],
            row_factory=row_factory,
            options="-c search_path=agent_data -c timezone=UTC",
        ) as raw:
            if principal:
                raw.execute(
                    "SELECT set_config('app.tenant',%s,true),set_config('app.actor',%s,true),"
                    "set_config('app.visibility',%s,true)",
                    (principal.tenant, principal.actor, principal.visibility),
                )
            yield PostgresDB(raw)
    else:
        path = os.getenv("AGENT_DB", "data/workbench.db")
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(path, timeout=30)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA journal_mode=WAL")
        try:
            with db:
                yield db
        finally:
            db.close()
