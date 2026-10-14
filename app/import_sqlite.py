"""Non-destructive import of terminal historical reports. Pending graphs must drain first."""

import os
import sqlite3
from pathlib import Path

from app.store import connection


def main():
    path = Path(os.getenv("AGENT_DB", "data/workbench.db")).resolve()
    if not path.exists():
        return
    with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as source:
        source.row_factory = sqlite3.Row
        rows = list(source.execute("SELECT * FROM runs"))
        if any(r["status"] not in {"completed", "rejected", "cancelled"} for r in rows):
            raise RuntimeError(
                "Drain or cancel legacy tasks before PostgreSQL import; no checkpoint is discarded"
            )
        with connection() as target:
            for row in rows:
                names = [
                    n
                    for n in row.keys()
                    if n
                    in {
                        "id",
                        "tenant",
                        "request_key",
                        "input",
                        "status",
                        "result",
                        "decision",
                        "error",
                        "created",
                        "requester",
                        "mode",
                    }
                ]
                if not target.execute("SELECT 1 FROM runs WHERE id=?", (row["id"],)).fetchone():
                    target.execute(
                        f"INSERT INTO runs({','.join(names)}) VALUES({','.join('?' for _ in names)})",
                        tuple(row[n] for n in names),
                    )
                    for event in source.execute(
                        "SELECT run_id,stage,detail,created FROM events WHERE run_id=? ORDER BY id",
                        (row["id"],),
                    ):
                        target.execute(
                            "INSERT INTO events(run_id,stage,detail,created) VALUES(?,?,?,?)", tuple(event)
                        )
    print(f"Historical report import checked: {len(rows)} terminal reports; source preserved.")


if __name__ == "__main__":
    main()
