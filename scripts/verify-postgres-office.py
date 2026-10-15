"""Isolated PostgreSQL acceptance; never uses the production database as a test target."""

import re
import subprocess
from pathlib import Path
from uuid import uuid4


def main():
    values = {}
    for line in Path("/opt/agent-workbench/shared/.env.production").read_text().splitlines():
        if "=" in line and not line.startswith("#"):
            key, value = line.split("=", 1)
            values[key] = value
    database = "office_validation_" + uuid4().hex + "_test"
    assert re.fullmatch(r"office_validation_[a-f0-9]{32}_test", database)
    base = [
        "docker",
        "compose",
        "--env-file",
        "/opt/agent-workbench/shared/.env.production",
        "-f",
        "compose.backend.yaml",
        "-f",
        "compose.office.yaml",
    ]

    def sql(command):
        subprocess.run(
            [
                "docker",
                "exec",
                "agent-workbench-postgres-1",
                "psql",
                "-U",
                "administrator",
                "-d",
                "postgres",
                "-v",
                "ON_ERROR_STOP=1",
                "-c",
                command,
            ],
            check=True,
            stdout=subprocess.DEVNULL,
        )

    sql("CREATE DATABASE " + database)
    try:
        migrate = base + [
            "run",
            "--rm",
            "--no-deps",
            "-e",
            f"AGENT_DATABASE_ADMIN_URL=postgresql://administrator:{values['POSTGRES_PASSWORD']}@postgres:5432/{database}",
            "execution-migrate",
        ]
        result = subprocess.run(migrate, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if result.returncode:
            raise RuntimeError("Isolated migration failed")
        api = f"postgresql://agent_api:{values['AGENT_API_DB_PASSWORD']}@postgres:5432/{database}"
        worker = f"postgresql://agent_worker:{values['AGENT_WORKER_DB_PASSWORD']}@postgres:5432/{database}"
        tests = base + [
            "run",
            "--rm",
            "--no-deps",
            "--user",
            "root",
            "-e",
            "APP_ENV=development",
            "-e",
            f"AGENT_DATABASE_ADMIN_URL=postgresql://administrator:{values['POSTGRES_PASSWORD']}@postgres:5432/{database}",
            "-e",
            f"PG_TEST_API_URL={api}",
            "-e",
            f"PG_TEST_WORKER_URL={worker}",
            "-v",
            str(Path.cwd() / "tests") + ":/acceptance-tests:ro",
            "worker",
            "sh",
            "-c",
            "pip install --quiet pytest langgraph-checkpoint-sqlite && python -m pytest /acceptance-tests/test_postgres.py /acceptance-tests/test_data_postgres.py -q -o cache_dir=/tmp/pytest-cache --basetemp /tmp/pg-acceptance --tb=short",
        ]
        result = subprocess.run(tests, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        print(result.stdout.decode(errors="replace"))
        if result.returncode:
            print(result.stderr.decode(errors="replace")[-1000:])
            raise RuntimeError("Isolated PostgreSQL tests failed")
    finally:
        sql("DROP DATABASE " + database)


if __name__ == "__main__":
    main()
