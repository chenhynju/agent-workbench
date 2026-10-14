import json
import os
import signal
import threading
import time
import uuid
from contextlib import ExitStack, contextmanager

from langgraph.types import Command

from app.db import postgres_enabled
from app.graph import build_graph
from app.runtime import exclusive_worker
from app.store import connection, init
from app.telemetry import emit
from app.usage import call_context


@contextmanager
def run_lock(run_id):
    if not postgres_enabled():
        yield True
        return
    import psycopg

    with psycopg.connect(os.environ["AGENT_DATABASE_URL"], autocommit=True) as db:
        locked = db.execute("SELECT pg_try_advisory_lock(hashtextextended(%s,0))", (run_id,)).fetchone()[0]
        try:
            yield locked
        finally:
            if locked:
                db.execute("SELECT pg_advisory_unlock(hashtextextended(%s,0))", (run_id,))


def tick(graph, worker_id=None):
    worker_id = worker_id or str(uuid.uuid4())
    with ExitStack() as locks:
        with connection() as db:
            db.execute("BEGIN IMMEDIATE")
            candidates = list(
                db.execute(
                    "SELECT * FROM runs WHERE status IN ('queued','resume') OR (status='running' AND lease_until<?) ORDER BY created LIMIT 20",
                    (time.time(),),
                )
            )
            run = None
            for candidate in candidates:
                if locks.enter_context(run_lock(candidate["id"])):
                    run = candidate
                    break
            if not run:
                return False
            db.execute(
                "UPDATE runs SET status='running',lease_owner=?,lease_until=? WHERE id=?",
                (worker_id, time.time() + 90, run["id"]),
            )
        emit("run_claimed", run_id=run["id"], tenant=run["tenant"], worker_id=worker_id)
        done = threading.Event()

        def renew():
            while not done.wait(10):
                try:
                    with connection() as db:
                        db.execute(
                            "UPDATE runs SET lease_until=? WHERE id=? AND lease_owner=? AND status='running'",
                            (time.time() + 90, run["id"], worker_id),
                        )
                except Exception as error:
                    emit(
                        "worker_lease_failed",
                        run_id=run["id"],
                        tenant=run["tenant"],
                        error_code=type(error).__name__,
                    )

        pulse = threading.Thread(target=renew, daemon=True)
        pulse.start()
        config = {"configurable": {"thread_id": run["id"]}, "recursion_limit": 20}
        token = call_context.set({"lease_owner": worker_id, "actor": run["requester"]})
        try:
            if run["workflow_version"] in {3, 4}:
                if run["workflow_version"] == 4:
                    from app.workbench.data.workflow import process as process_workbench
                else:
                    from app.workbench.workflow import process as process_workbench
                result, status = process_workbench(run, graph.checkpointer) if run["workflow_version"] == 4 else process_workbench(run)
                with connection() as db:
                    db.execute("UPDATE runs SET status=?,result=?,error=NULL,lease_owner=NULL,lease_until=NULL WHERE id=? AND lease_owner=? AND status IN ('running','cancel_requested')",
                               (status, json.dumps(result, ensure_ascii=False), run["id"], worker_id))
                return True
            if run["workflow_version"] not in {1, 2}:
                raise RuntimeError("Unsupported workflow version")
            snapshot = graph.get_state(config)
            if run["decision"] is not None:
                payload = (
                    Command(resume=bool(run["decision"]))
                    if any(t.interrupts for t in snapshot.tasks)
                    else None
                )
            elif snapshot.values:
                payload = None
            else:
                payload = {
                    "run_id": run["id"],
                    "execution_mode": run["mode"],
                    "tenant": run["tenant"],
                    "routing": json.loads(run["routing"]) if run["routing"] else {},
                    **json.loads(run["input"]),
                }
            result = graph.invoke(payload, config, durability="sync")
            status = (
                "awaiting_approval"
                if result.get("__interrupt__")
                else ("completed" if result.get("approved") else "rejected")
            )
            with connection() as db:
                updated = db.execute(
                    "UPDATE runs SET status=?,result=?,error=NULL,lease_owner=NULL,lease_until=NULL WHERE id=? AND status='running' AND lease_owner=?",
                    (status, json.dumps(result.get("report"), ensure_ascii=False), run["id"], worker_id),
                )
                if updated.rowcount:
                    db.execute(
                        "INSERT INTO events(run_id,stage,detail) VALUES(?,?,?)", (run["id"], status, "{}")
                    )
                    emit("run_finished", run_id=run["id"], tenant=run["tenant"], status=status)
        except Exception as exc:
            code = getattr(exc, "code", type(exc).__name__)
            if run["workflow_version"] in {3, 4}:
                code = str(exc)[:250]
            with connection() as db:
                updated = db.execute(
                    "UPDATE runs SET status=CASE WHEN status='cancel_requested' THEN 'cancelled' ELSE 'failed' END,error=?,lease_owner=NULL,lease_until=NULL WHERE id=? AND status IN ('running','cancel_requested') AND lease_owner=?",
                    (code, run["id"], worker_id),
                )
                if updated.rowcount:
                    db.execute(
                        "INSERT INTO events(run_id,stage,detail) VALUES(?,?,?)",
                        (run["id"], "failed", json.dumps({"error_code": code})),
                    )
                    emit(
                        "run_failed", run_id=run["id"], tenant=run["tenant"], status="failed", error_code=code
                    )
        finally:
            call_context.reset(token)
            done.set()
            pulse.join(timeout=2)
    return True


def serve(database_path):
    init()
    if not postgres_enabled():
        with connection() as db:
            db.execute("UPDATE runs SET lease_until=0 WHERE status='running'")
    graph, checkpoint = build_graph(database_path + ".checkpoints")
    stopped = threading.Event()
    worker_id = str(uuid.uuid4())
    emit("worker_started", worker_id=worker_id)
    for name in (signal.SIGINT, signal.SIGTERM):
        signal.signal(name, lambda *_: stopped.set())

    def heartbeat():
        while not stopped.is_set():
            try:
                with connection() as db:
                    db.execute(
                        "INSERT INTO worker_state(id,heartbeat) VALUES(?,?) ON CONFLICT(id) DO UPDATE SET heartbeat=excluded.heartbeat",
                        (worker_id, time.time()),
                    )
            except Exception as error:
                emit("worker_heartbeat_failed", worker_id=worker_id, error_code=type(error).__name__)
            stopped.wait(5)

    pulse = threading.Thread(target=heartbeat, daemon=True)
    pulse.start()
    try:
        while not stopped.is_set():
            if not tick(graph, worker_id):
                stopped.wait(0.5)
    finally:
        stopped.set()
        pulse.join(timeout=6)
        checkpoint.close()


def main():
    database_path = os.getenv("AGENT_DB", "data/workbench.db")
    if os.getenv("AGENT_WORKER_DATABASE_URL"):
        os.environ["AGENT_DATABASE_URL"] = os.environ["AGENT_WORKER_DATABASE_URL"]
    if postgres_enabled():
        serve(database_path)
    else:
        with exclusive_worker(database_path):
            serve(database_path)


if __name__ == "__main__":
    main()
