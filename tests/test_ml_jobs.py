import time

import pytest

from app.security import Principal
from app.store import connection
from app.workbench.data.datasets import DatasetInvalid
from app.workbench.data.governance import publish_dictionary
from app.workbench.ml.contracts import ExperimentPlan
from app.workbench.ml.jobs import claim, enqueue, expire_leases, finish, heartbeat, owned_job, request_cancel
from app.workbench.ml.repository import confirm_plan, create_plan
from tests.test_dataset_governance import prepare

pytest_plugins = ["tests.test_dataset_versions"]


def confirmed(root):
    principal = Principal("org-a", "writer")
    identifier, _, _, _, detail, _, dictionary = prepare(root, principal)
    dictionary.columns[0].role = "feature"
    dictionary.columns[0].available_at = "before_prediction"
    dictionary.columns[1].role = "target"
    dictionary.columns[1].unit = "CNY"
    dictionary.columns[1].label_definition = "measured amount"
    with connection(principal) as db:
        db.execute("BEGIN IMMEDIATE")
        governance = publish_dictionary(db, identifier, principal, dictionary, 0)
        plan = ExperimentPlan.model_validate({
            "dataset_ref": {**detail["dataset_ref"], "governance_hash": governance["governance_hash"]},
            "goal": "estimate amount", "task": "regression", "target": "value", "target_unit": "CNY",
            "label_definition": "measured amount", "sample_unit": "one row", "prediction_time": "before value",
            "features": [{"name": "id", "kind": "categorical", "available_at": "before_prediction", "privacy": "internal"}],
            "split": {"strategy": "random"}, "candidates": [{"algorithm": "linear"}], "primary_metric": "mae",
        })
        saved = create_plan(db, plan, principal, "plan-create")
        confirm_plan(db, saved["id"], principal, 1, plan.digest())
    return principal, plan, saved


def queue(db, principal, plan, saved, key="job-create", quota=120, now=None):
    return enqueue(db, principal, saved["id"], plan.digest(), key, "a" * 64, "immutable-input", "b" * 64, quota, now=now)


def test_unqualified_extension_rejected_before_packet_or_budget(dataset_client, monkeypatch):
    from types import SimpleNamespace

    from app.workbench.ml import api
    from app.workbench.ml.contracts import Candidate
    from app.workbench.ml.runtime import LocalPool

    _, root = dataset_client
    principal, plan, _ = confirmed(root)
    plan.candidates = [Candidate(algorithm='bayesian_ridge')]
    with connection(principal) as db:
        db.execute('BEGIN IMMEDIATE')
        saved = create_plan(db, plan, principal, 'extension-plan')
        confirm_plan(db, saved['id'], principal, 1, plan.digest())

    monkeypatch.setattr(LocalPool, 'from_environment', classmethod(lambda cls: SimpleNamespace(config={})))

    def forbidden_packet(*args, **kwargs):
        raise AssertionError('packet must not be persisted for an unqualified algorithm')

    monkeypatch.setattr(api, 'packet_file', forbidden_packet)
    with pytest.raises(ValueError, match='requalified_cpu_image'):
        api.enqueue_packet(principal, saved['id'], plan.digest(), 'extension-job', 'a' * 64, {})
    with connection(principal) as db:
        assert db.execute('SELECT count(*) FROM wb_ml_jobs').fetchone()[0] == 0
        assert db.execute('SELECT count(*) FROM wb_ml_cpu_ledger').fetchone()[0] == 0


def test_budget_idempotence_and_owner_isolation(dataset_client):
    _, root = dataset_client
    principal, plan, saved = confirmed(root)
    with connection(principal) as db:
        db.execute("BEGIN IMMEDIATE")
        job = queue(db, principal, plan, saved)
        assert queue(db, principal, plan, saved)["id"] == job["id"]
        with pytest.raises(DatasetInvalid, match="cpu_budget_exceeded"):
            queue(db, principal, plan, saved, "another")
        with pytest.raises(DatasetInvalid, match="not_visible"):
            owned_job(db, job["id"], Principal("org-b", "writer"))
        assert len(db.execute("SELECT * FROM wb_ml_cpu_ledger").fetchall()) == 1
        request_cancel(db, job["id"], principal)
        assert db.execute("SELECT charged_seconds FROM wb_ml_cpu_ledger").fetchone()["charged_seconds"] == 0
        assert queue(db, principal, plan, saved, "new-after-cancel")["status"] == "queued"


def test_fencing_cancellation_requires_actual_runtime_reclamation(dataset_client):
    _, root = dataset_client
    principal, plan, saved = confirmed(root)
    now = time.time()
    with connection(principal) as db:
        db.execute("BEGIN IMMEDIATE")
        original = queue(db, principal, plan, saved, now=now)
        job = claim(db, "worker-1", now=now)
        assert job["fencing"] == 1 and job["id"] == original["id"]
        with pytest.raises(DatasetInvalid, match="stale"):
            heartbeat(db, job["id"], "worker-2", 1, now=now + 1)
        request_cancel(db, job["id"], principal, now=now + 1)
        assert heartbeat(db, job["id"], "worker-1", 1, now=now + 2) == "cancel_requested"
        with pytest.raises(DatasetInvalid, match="reclamation"):
            finish(db, job["id"], "worker-1", 1, 2, now=now + 3)
        finish(db, job["id"], "worker-1", 1, 2.2, runtime_reclaimed=True, now=now + 3)
        final = owned_job(db, job["id"], principal)
        assert final["status"] == "cancelled" and final["charged_seconds"] == 3
        with pytest.raises(DatasetInvalid, match="stale"):
            finish(db, job["id"], "worker-1", 1, 2.2, runtime_reclaimed=True, now=now + 4)


def test_expired_worker_cannot_publish_or_automatically_repeat_fits(dataset_client):
    _, root = dataset_client
    principal, plan, saved = confirmed(root)
    now = time.time()
    with connection(principal) as db:
        db.execute("BEGIN IMMEDIATE")
        queue(db, principal, plan, saved, now=now)
        job = claim(db, "lost-worker", lease_seconds=5, now=now)
        assert expire_leases(db, now + 6) == [job["id"]]
        assert claim(db, "new-worker", now=now + 6) is None
        with pytest.raises(DatasetInvalid, match="stale"):
            finish(db, job["id"], "lost-worker", 1, 1, {"fake": "late"}, runtime_reclaimed=True, now=now + 6)
        assert owned_job(db, job["id"], principal)["charged_seconds"] == 120
        assert expire_leases(db, now + 10) == []
