"""Real non-bypass PostgreSQL roles, never a production database."""

import hashlib
import os
import time
import uuid

import psycopg
import pytest

from app.security import Principal
from app.store import connection
from app.workbench.data.datasets import DatasetInvalid, snapshot_metadata, version_detail, visible_version
from app.workbench.data.governance import Dictionary, backfill_verified, publish_dictionary
from app.workbench.data.retention import cleanup_retired, retire_expired
from app.workbench.ml.contracts import ExperimentPlan
from app.workbench.ml.jobs import enqueue
from app.workbench.ml.repository import confirm_plan, create_plan
from tests.test_dataset_versions import publish_fixture

pytestmark = pytest.mark.skipif(not os.getenv("PG_TEST_API_URL"), reason="Isolated PostgreSQL required")


def test_tenant_budget_counts_other_self_actor_and_restores_visibility(monkeypatch, tmp_path):
    tenant = str(uuid.uuid4())
    monkeypatch.setenv('WORKBENCH_DIR', str(tmp_path))
    monkeypatch.setenv('AGENT_DATABASE_URL', os.environ['PG_TEST_WORKER_URL'])
    versions = {}
    for actor in ('first', 'second'):
        versions[actor] = publish_fixture(tmp_path / actor, tenant=tenant, owner=actor)[0]
    monkeypatch.setenv('AGENT_DATABASE_URL', os.environ['PG_TEST_API_URL'])
    plans = {}
    for actor, identifier in versions.items():
        principal = Principal(tenant, actor, 'self')
        with connection(principal) as db:
            db.execute('BEGIN IMMEDIATE')
            row = visible_version(db, identifier, principal)
            detail = version_detail(row, snapshot_metadata(db, row))
            backfill_verified(db, row, detail, principal)
            dictionary = Dictionary.model_validate({'columns': [
                {'name': 'id', 'logical_dtype': 'string', 'role': 'feature', 'privacy': 'internal', 'available_at': 'before_prediction'},
                {'name': 'value', 'logical_dtype': 'decimal', 'role': 'target', 'privacy': 'internal', 'unit': 'CNY', 'label_definition': 'measured amount'},
                {'name': 'note', 'logical_dtype': 'string', 'privacy': 'internal'}],
                'allowed_purposes': ['view', 'train'], 'expires_at': time.time()+3600})
            policy = publish_dictionary(db, identifier, principal, dictionary, 0)
            plan = ExperimentPlan.model_validate({'dataset_ref': {**detail['dataset_ref'], 'governance_hash': policy['governance_hash']},
                'goal': 'test tenant budget admission only', 'task': 'regression', 'target': 'value', 'target_unit': 'CNY',
                'label_definition': 'measured amount', 'sample_unit': 'one row', 'prediction_time': 'before value',
                'features': [{'name': 'id', 'kind': 'categorical', 'available_at': 'before_prediction', 'privacy': 'internal'}],
                'split': {'strategy': 'random'}, 'candidates': [{'algorithm': 'linear'}], 'primary_metric': 'mae'})
            saved = create_plan(db, plan, principal, 'budget-plan-' + actor)
            confirm_plan(db, saved['id'], principal, 1, plan.digest())
            plans[actor] = saved
    second = Principal(tenant, 'second', 'self')
    with connection(second) as db:
        db.execute('BEGIN IMMEDIATE')
        enqueue(db, second, plans['second']['id'], plans['second']['plan_hash'], 'other-actor-reservation', 'a'*64, 'no-fit-budget-test-input', 'b'*64, 120)
    first = Principal(tenant, 'first', 'self')
    with connection(first) as db:
        db.execute('BEGIN IMMEDIATE')
        assert db.execute('SELECT COUNT(*) FROM wb_ml_cpu_ledger').fetchone()[0] == 0
        with pytest.raises(DatasetInvalid, match='cpu_budget_exceeded'):
            enqueue(db, first, plans['first']['id'], plans['first']['plan_hash'], 'must-not-overreserve', 'a'*64, 'no-fit-budget-test-input', 'b'*64, 120)
        assert db.execute("SELECT current_setting('app.visibility')").fetchone()[0] == 'self'
        assert db.execute('SELECT COUNT(*) FROM wb_ml_jobs').fetchone()[0] == 0
        assert db.execute('SELECT COUNT(*) FROM wb_ml_cpu_ledger').fetchone()[0] == 0


def test_governance_parent_force_rls_and_immutable_api(monkeypatch, tmp_path):
    tenant = str(uuid.uuid4())
    monkeypatch.setenv("AGENT_DATABASE_URL", os.environ["PG_TEST_WORKER_URL"])
    monkeypatch.setenv("WORKBENCH_DIR", str(tmp_path))
    with connection() as db:
        assert db.execute("SELECT current_database()").fetchone()[0].endswith("_test")
    identifier, _, _ = publish_fixture(tmp_path, tenant=tenant)
    monkeypatch.setenv("AGENT_DATABASE_URL", os.environ["PG_TEST_API_URL"])
    principal = Principal(tenant, "writer", "self")
    with connection(principal) as db:
        row = visible_version(db, identifier, principal)
        metadata = snapshot_metadata(db, row)
    detail = version_detail(row, metadata)
    with connection(principal) as db:
        saved = backfill_verified(db, row, detail, principal)
        assert saved["status"] == "verified"
        dictionary = Dictionary.model_validate({"columns": [
            {"name": "id", "logical_dtype": "string", "role": "feature", "privacy": "internal", "available_at": "before_prediction"},
            {"name": "value", "logical_dtype": "decimal", "role": "target", "unit": "CNY", "label_definition": "measured amount", "privacy": "internal"},
            {"name": "note", "logical_dtype": "string", "privacy": "internal"}],
            "allowed_purposes": ["view", "train"], "expires_at": time.time() + 3600})
        db.execute("BEGIN IMMEDIATE")
        governance = publish_dictionary(db, identifier, principal, dictionary, 0)
        plan = ExperimentPlan.model_validate({
            "dataset_ref": {**detail["dataset_ref"], "governance_hash": governance["governance_hash"]},
            "goal": "estimate amount", "task": "regression", "target": "value", "target_unit": "CNY",
            "label_definition": "measured amount", "sample_unit": "one row", "prediction_time": "before value",
            "features": [{"name": "id", "kind": "categorical", "available_at": "before_prediction", "privacy": "internal"}],
            "split": {"strategy": "random"}, "candidates": [{"algorithm": "linear"}], "primary_metric": "mae"})
        persisted = create_plan(db, plan, principal, str(uuid.uuid4()))
        assert confirm_plan(db, persisted["id"], principal, 1, plan.digest())["status"] == "confirmed"
        from app.workbench.ml.jobs import enqueue

        packet = tmp_path / "control-only-rls-fixture.json"
        packet.write_bytes(b"{}")
        job = enqueue(db, principal, persisted["id"], plan.digest(), str(uuid.uuid4()), "a" * 64,
                      str(packet), hashlib.sha256(packet.read_bytes()).hexdigest(), 120)
        proposal_id = str(uuid.uuid4())
        db.execute("INSERT INTO wb_ml_proposals(id,version_id,tenant,owner,request_key,request_hash,goal,status,routing,created_at) VALUES(?,?,?,?,?,?,?,'queued','{}',?)", (proposal_id, identifier, tenant, "writer", proposal_id, "b" * 64, "control-only proposal", time.time()))
        for table in ("wb_dataset_schemas", "wb_data_governance_revisions", "wb_ml_plans", "wb_ml_plan_revisions", "wb_ml_jobs", "wb_ml_cpu_ledger", "wb_ml_job_events", "wb_ml_job_sources", "wb_ml_proposals"):
            flags = db.execute("SELECT relrowsecurity,relforcerowsecurity FROM pg_class WHERE relname=?", (table,)).fetchone()
            assert flags["relrowsecurity"] and flags["relforcerowsecurity"]
    for other in (Principal(str(uuid.uuid4()), "writer"), Principal(tenant, "other", "self")):
        with connection(other) as db:
            assert not db.execute("SELECT * FROM wb_dataset_schemas WHERE version_id=?", (identifier,)).fetchall()
            assert not db.execute("SELECT * FROM wb_data_governance_revisions WHERE version_id=?", (identifier,)).fetchall()
            assert not db.execute("SELECT * FROM wb_ml_plans WHERE id=?", (persisted["id"],)).fetchall()
            assert not db.execute("SELECT * FROM wb_ml_plan_revisions WHERE plan_id=?", (persisted["id"],)).fetchall()
            assert not db.execute("SELECT * FROM wb_ml_jobs WHERE id=?", (job["id"],)).fetchall()
            assert not db.execute("SELECT * FROM wb_ml_cpu_ledger WHERE job_id=?", (job["id"],)).fetchall()
            assert not db.execute("SELECT * FROM wb_ml_job_events WHERE job_id=?", (job["id"],)).fetchall()
            assert not db.execute("SELECT * FROM wb_ml_job_sources WHERE job_id=?", (job["id"],)).fetchall()
            assert not db.execute("SELECT * FROM wb_ml_proposals WHERE id=?", (proposal_id,)).fetchall()
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with connection(principal) as db:
            db.execute("UPDATE wb_dataset_schemas SET payload='{}' WHERE version_id=?", (identifier,))
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with connection(Principal(str(uuid.uuid4()), "writer")) as db:
            db.execute("INSERT INTO wb_dataset_schemas(id,version_id,tenant,owner,schema_version,payload,schema_hash,source_hash) "
                       "VALUES(?,?,?,?,2,'{}','x','x')", (str(uuid.uuid4()), identifier, tenant, "writer"))
    # Retirement uses the real worker role; the API must observe its tombstone.
    monkeypatch.setenv("AGENT_DATABASE_URL", os.environ["PG_TEST_WORKER_URL"])
    event = retire_expired(principal, identifier, governance["governance_hash"], now=dictionary.expires_at + 1)
    assert retire_expired(principal, identifier, governance["governance_hash"]) == event
    with connection(principal) as db:
        invalidated = db.execute("SELECT status,confirmed_hash FROM wb_ml_plans WHERE id=?", (persisted["id"],)).fetchone()
        assert invalidated["status"] == "data_unavailable" and invalidated["confirmed_hash"] is None
        invalidated_job = db.execute("SELECT status,charged_seconds FROM wb_ml_jobs WHERE id=?", (job["id"],)).fetchone()
        assert invalidated_job["status"] == "cancelled" and invalidated_job["charged_seconds"] == 0
    assert cleanup_retired(principal, identifier)["status"] == "outputs_removed"
    monkeypatch.setenv("AGENT_DATABASE_URL", os.environ["PG_TEST_API_URL"])
    from fastapi import HTTPException
    with connection(principal) as db, pytest.raises(HTTPException) as retired:
        visible_version(db, identifier, principal)
    assert retired.value.status_code == 410
