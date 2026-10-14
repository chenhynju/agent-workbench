"""Physical lifecycle on private synthetic files, never real uploads/backups."""
import hashlib
import json
import os
import time
import uuid

import pytest

from app.security import Principal
from app.store import connection
from app.workbench.data.datasets import DatasetInvalid
from app.workbench.data.governance import publish_dictionary
from app.workbench.data.lifecycle import PolicyRequest, publish_policy, register_file
from app.workbench.data.retention import cleanup_retired, retire_expired
from tests.test_bridge import signed
from tests.test_dataset_governance import prepare

pytest_plugins = ["tests.test_dataset_versions"]


def make_dataset(root, principal):
    identifier, machine, _, row, _, _, dictionary = prepare(root, principal)
    original = root / (identifier + '-original.csv')
    original.write_bytes(b'private,id,value\nrow,001,12.50\n')
    sha = hashlib.sha256(original.read_bytes()).hexdigest()
    manifest = json.loads(row['manifest'])
    source = manifest['input_assets'][0]['id']
    manifest['input_assets'][0]['sha256'] = sha
    with connection(principal) as db:
        db.execute('UPDATE wb_assets SET path=?,sha256=?,size=? WHERE id=?', (str(original), sha, original.stat().st_size, source))
        db.execute('UPDATE wb_dataset_versions SET manifest=? WHERE id=?', (json.dumps(manifest), identifier))
        governance = publish_dictionary(db, identifier, principal, dictionary, 0)
    return identifier, machine, original, source, governance, dictionary.expires_at


def consent(version, principal, revision=0, remove=True):
    with connection(principal) as db:
        db.execute('BEGIN IMMEDIATE')
        return publish_policy(db, version, principal, PolicyRequest(expected_revision=revision,
                              policy={'remove_originals': remove, 'backup_scope': 'registered_local_only'}))


def retire(version, principal, governance, expiry):
    return retire_expired(principal, version, governance['governance_hash'], now=expiry + 1)


def test_original_and_registered_backup_delete_only_after_expiry_and_consent(dataset_client):
    _, root = dataset_client
    principal = Principal('org-a', 'writer')
    version, _, original, source, governance, expiry = make_dataset(root, principal)
    backup = root / 'private-backup.csv'
    backup.write_bytes(original.read_bytes())
    with connection(principal) as db:
        register_file(db, version, principal, str(backup), 'backup')
    consent(version, principal)
    assert original.exists() and backup.exists()
    retire(version, principal, governance, expiry)
    result = cleanup_retired(principal, version)
    assert result['status'] == 'outputs_removed' and result['remaining'] == []
    assert not original.exists() and not backup.exists()
    with connection(principal) as db:
        assert not db.execute('SELECT id FROM wb_assets WHERE id=?', (source,)).fetchone()
        assert db.execute('SELECT status FROM wb_asset_disposals WHERE asset_id=?', (source,)).fetchone()['status'] == 'deleted'
    assert cleanup_retired(principal, version)['status'] == 'outputs_removed'
    with pytest.raises(DatasetInvalid, match='original_disposal_irreversible'):
        consent(version, principal, revision=1, remove=False)


def test_default_preserves_original_and_reports_external_backup_gap(dataset_client):
    _, root = dataset_client
    principal = Principal('org-a', 'writer')
    version, _, original, _, governance, expiry = make_dataset(root, principal)
    retire(version, principal, governance, expiry)
    result = cleanup_retired(principal, version)
    assert original.exists()
    assert 'source_assets_retained_without_disposal_consent' in result['remaining']
    assert 'external_backups_and_restore_reconciliation_pending' in result['remaining']


def test_shared_versions_require_all_retired_and_consented(dataset_client):
    _, root = dataset_client
    principal = Principal('org-a', 'writer')
    first, _, original, source, policy, expiry = make_dataset(root, principal)
    second, _, _, _, policy2, expiry2 = make_dataset(root, principal)
    with connection(principal) as db:
        manifest = json.loads(db.execute('SELECT manifest FROM wb_dataset_versions WHERE id=?', (second,)).fetchone()['manifest'])
        manifest['input_assets'] = [{'id': source, 'sha256': hashlib.sha256(original.read_bytes()).hexdigest()}]
        db.execute('UPDATE wb_dataset_versions SET manifest=? WHERE id=?', (json.dumps(manifest), second))
    consent(first, principal)
    retire(first, principal, policy, expiry)
    assert cleanup_retired(principal, first)['status'] == 'retry_required'
    assert original.exists()
    retire(second, principal, policy2, expiry2)
    assert cleanup_retired(principal, first)['status'] == 'retry_required'  # No second consent yet.
    consent(second, principal)
    assert cleanup_retired(principal, first)['status'] == 'outputs_removed'
    assert not original.exists()


def test_ungoverned_office_reference_pins_original(dataset_client):
    _, root = dataset_client
    principal = Principal('org-a', 'writer')
    version, _, original, source, policy, expiry = make_dataset(root, principal)
    with connection(principal) as db:
        db.execute("INSERT INTO runs(id,tenant,requester,request_key,input,status,workflow_version) VALUES(?,?,?,?,?,'completed',3)",
                   (str(uuid.uuid4()), principal.tenant, 'another-member', str(uuid.uuid4()), json.dumps({'assets': [source]})))
    consent(version, principal)
    retire(version, principal, policy, expiry)
    result = cleanup_retired(principal, version)
    assert original.exists() and 'shared_or_ungoverned_source_reference' in result['remaining']


def completed_job(root, principal, version, status='completed', container=None):
    plan, job = str(uuid.uuid4()), str(uuid.uuid4())
    packet = root / (job + '-packet.json')
    packet.write_bytes(b'{"private_rows":[1,2,3]}')
    output = root / (job + '.output.json')
    output.write_bytes(b'{"frozen":"private_weights"}')
    with connection(principal) as db:
        db.execute("INSERT INTO wb_ml_plans(id,version_id,tenant,owner,revision,payload,plan_hash,status,expires_at,request_key,request_hash) VALUES(?,?,?,?,1,'{}','hash','confirmed',?,?,?)",
                   (plan, version, principal.tenant, principal.actor, time.time() + 3600, str(uuid.uuid4()), 'hash'))
        db.execute("INSERT INTO wb_ml_jobs(id,plan_id,tenant,owner,request_key,request_hash,status,phase,plan_hash,split_hash,input_ref,input_hash,reserved_seconds,created_at,updated_at,result,container_id) VALUES(?,?,?,?,?,?,?,'train','hash','split',?,?,120,?,?,?,?)",
                   (job, plan, principal.tenant, principal.actor, str(uuid.uuid4()), 'hash', status, str(packet),
                    hashlib.sha256(packet.read_bytes()).hexdigest(), time.time(), time.time(), '{"frozen":"private_weights","predictions":[1,2]}', container))
    return job, packet, output


def test_model_db_and_copies_wait_for_actual_reclamation(dataset_client):
    _, root = dataset_client
    principal = Principal('org-a', 'writer')
    version, _, original, _, policy, expiry = make_dataset(root, principal)
    job, packet, output = completed_job(root, principal, version, 'running', 'a' * 64)
    consent(version, principal)
    retire(version, principal, policy, expiry)
    pending = cleanup_retired(principal, version)
    assert 'ml_runtime_reclamation_pending' in pending['remaining']
    assert original.exists() and packet.exists() and output.exists()
    with connection(principal) as db:
        assert db.execute('SELECT result FROM wb_ml_jobs WHERE id=?', (job,)).fetchone()['result']
        db.execute("UPDATE wb_ml_jobs SET status='cancelled',container_id=NULL WHERE id=?", (job,))
    done = cleanup_retired(principal, version)
    assert done['status'] == 'outputs_removed'
    assert not packet.exists() and not output.exists() and not original.exists()
    with connection(principal) as db:
        assert db.execute('SELECT result FROM wb_ml_jobs WHERE id=?', (job,)).fetchone()['result'] is None


def test_tampered_registered_archive_is_preserved_for_retry(dataset_client):
    _, root = dataset_client
    principal = Principal('org-a', 'writer')
    version, _, _, _, policy, expiry = make_dataset(root, principal)
    archive = root / 'archive.zip'
    archive.write_bytes(b'private')
    with connection(principal) as db:
        register_file(db, version, principal, str(archive), 'archive')
    archive.write_bytes(b'changed')
    retire(version, principal, policy, expiry)
    result = cleanup_retired(principal, version)
    assert result['status'] == 'retry_required' and archive.exists()
    assert result['lifecycle']['failures'][0]['code'] == 'retention_file_hash_mismatch'


def test_policy_signed_scope_cas_owner_and_tombstone_metadata(dataset_client):
    client, root = dataset_client
    principal = Principal('org-a', 'writer')
    version, _, _, _, governance, expiry = make_dataset(root, principal)
    url = f'/api/workbench/datasets/{version}/retention'
    body = {'expected_revision': 0, 'policy': {'remove_originals': False, 'backup_scope': 'external_pending'}}
    assert client.request('POST', url, **signed('POST', url, body=body, scopes=['datasets:read'])).status_code == 403
    assert client.request('POST', url, **signed('POST', url, body=body, actor='other', scopes=['datasets:manage'])).status_code == 404
    assert client.request('POST', url, **signed('POST', url, body=body, scopes=['datasets:manage'])).status_code == 200
    assert client.request('POST', url, **signed('POST', url, body=body, scopes=['datasets:manage'])).status_code == 409
    retire(version, principal, governance, expiry)
    response = client.request('GET', url, **signed('GET', url, scopes=['datasets:read']))
    assert response.status_code == 200 and response.json()['revision'] == 1
    assert str(root) not in response.text and 'private_rows' not in response.text
    assert client.request('GET', url, **signed('GET', url, tenant='other', scopes=['datasets:read'])).status_code == 404


@pytest.mark.skipif(not os.getenv('PG_TEST_API_URL'), reason='Isolated PostgreSQL required')
def test_postgres_lifecycle_rls_and_physical_original(monkeypatch, tmp_path):
    monkeypatch.setenv('AGENT_DATABASE_URL', os.environ['PG_TEST_WORKER_URL'])
    monkeypatch.setenv('WORKBENCH_DIR', str(tmp_path))
    with connection() as db:
        assert db.execute('SELECT current_database()').fetchone()[0].endswith('_test')
    principal = Principal('org-a', 'writer')
    version, _, original, _, governance, expiry = make_dataset(tmp_path, principal)
    monkeypatch.setenv('AGENT_DATABASE_URL', os.environ['PG_TEST_API_URL'])
    consent(version, principal)
    with connection(Principal('org-other', 'writer')) as db:
        assert not db.execute('SELECT * FROM wb_retention_policies').fetchall()
    with connection(principal) as db, pytest.raises(DatasetInvalid, match='retention_worker_role_required'):
        register_file(db, version, principal, str(original), 'backup')
    monkeypatch.setenv('AGENT_DATABASE_URL', os.environ['PG_TEST_WORKER_URL'])
    retire(version, principal, governance, expiry)
    assert cleanup_retired(principal, version)['status'] == 'outputs_removed'
    assert not original.exists()
    monkeypatch.setenv('AGENT_DATABASE_URL', os.environ['PG_TEST_API_URL'])
    with connection(Principal('org-other', 'writer')) as db:
        assert not db.execute('SELECT * FROM wb_asset_disposals').fetchall()
    with connection(principal) as db:
        for table in ('wb_retention_policies', 'wb_retention_files', 'wb_asset_disposals'):
            flags = db.execute('SELECT relrowsecurity,relforcerowsecurity FROM pg_class WHERE relname=?', (table,)).fetchone()
            assert flags['relrowsecurity'] and flags['relforcerowsecurity']


def test_policy_publication_requeues_already_cleaned_version(dataset_client):
    from app.workbench.data.retention_supervisor import scan_once

    _, root = dataset_client
    principal = Principal('org-a', 'writer')
    version, _, original, _, _, expiry = make_dataset(root, principal)
    assert scan_once(now=expiry + 1)[0]['status'] == 'outputs_removed'
    assert original.exists()
    consent(version, principal)
    assert scan_once(now=expiry + 70)[0]['status'] == 'outputs_removed'
    assert not original.exists()


def test_idempotent_or_rejected_enqueue_leaves_no_orphan_packets(dataset_client):
    from app.workbench.ml.api import enqueue_packet
    from tests.test_ml_jobs import confirmed

    _, root = dataset_client
    principal, plan, saved = confirmed(root)
    packet = {'private_rows': [1, 2, 3]}
    job = enqueue_packet(principal, saved['id'], plan.digest(), 'same-request', 'a' * 64, packet)
    assert len(list(root.rglob('packet.json'))) == 1
    again = enqueue_packet(principal, saved['id'], plan.digest(), 'same-request', 'a' * 64, packet)
    assert again['id'] == job['id'] and len(list(root.rglob('packet.json'))) == 1
    with pytest.raises(DatasetInvalid, match='cpu_budget_exceeded'):
        # The first 120s reservation is already held; force a deterministic failure.
        from unittest.mock import patch
        with patch.dict(os.environ, {'ML_MONTHLY_CPU_SECONDS': '120'}):
            enqueue_packet(principal, saved['id'], plan.digest(), 'over-budget', 'a' * 64, packet)
    assert len(list(root.rglob('packet.json'))) == 1


def test_cancel_cannot_return_expired_job_predictions_before_physical_cleanup(dataset_client):
    from app.workbench.ml.api import cancel, enqueue_packet
    from app.workbench.ml.jobs import claim, finish
    from tests.test_ml_jobs import confirmed

    _, root = dataset_client
    principal, plan, saved = confirmed(root)
    job = enqueue_packet(principal, saved['id'], plan.digest(), 'expired-cancel', 'a' * 64, {'rows': [1, 2]})
    with connection(principal) as db:
        claimed = claim(db, 'test-control-worker')
        finish(db, job['id'], 'test-control-worker', claimed['fencing'], 0,
               {'predictions': ['private_customer_value']}, runtime_reclaimed=True)
        policy = db.execute('SELECT expires_at FROM wb_data_governance_revisions WHERE version_id=?', (plan.dataset_ref.version_id,)).fetchone()
    retire_expired(principal, plan.dataset_ref.version_id, plan.dataset_ref.governance_hash, now=policy['expires_at'] + 1)
    with connection(principal) as db:
        assert db.execute('SELECT result FROM wb_ml_jobs WHERE id=?', (job['id'],)).fetchone()['result']
    response = cancel(uuid.UUID(job['id']), principal)
    assert 'result' not in response and response['data_status'] == 'unavailable'
