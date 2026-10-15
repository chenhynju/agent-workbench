"""Controller state recovery only; these tests do not claim real training."""
import hashlib

import pytest

from app.store import connection
from app.workbench.ml.jobs import enqueue, owned_job
from app.workbench.ml.runtime import ReclamationError
from app.workbench.ml.worker import tick
from tests.test_ml_jobs import confirmed

pytest_plugins = ["tests.test_dataset_versions"]


@pytest.mark.parametrize("registered", [False, True])
def test_one_shot_unknown_outcome_is_fenced_and_never_refitted(dataset_client, registered):
    _, root = dataset_client
    principal, plan, saved = confirmed(root)
    path = root / "sealed-input.json"
    path.write_bytes(b"{}")
    with connection(principal) as db:
        db.execute("BEGIN IMMEDIATE")
        job = enqueue(db, principal, saved["id"], plan.digest(), "unknown-outcome",
                      "a" * 64, str(path), hashlib.sha256(path.read_bytes()).hexdigest(), 120)

    class Pool:
        executions = 0
        removed = []

        def reconcile(self, known):
            assert job["id"] in known

        def execute(self, claimed, beat, register):
            self.executions += 1
            if registered:
                register("owned-test-container")
            raise ReclamationError("container_creation_outcome_uncertain")

        def remove(self, container, identifier):
            self.removed.append((container, identifier))

    pool = Pool()
    assert tick(pool, "one-shot") is True
    with connection(principal) as db:
        final = owned_job(db, job["id"], principal)
        assert final["status"] == "lease_lost"
        assert final["fencing"] > 1
        assert final["container_id"] is None
        assert final["error_code"] == "lease_expired_runtime_reclaimed"
        assert final["charged_seconds"] == 120
        assert db.execute("SELECT COUNT(*) FROM wb_retention_files WHERE job_id=? AND kind='ml_input'", (job["id"],)).fetchone()[0] == 1
    assert tick(pool, "next-controller") is False
    assert pool.executions == 1
    assert pool.removed == ([("owned-test-container", job["id"])] if registered else [])
