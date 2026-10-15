"""Actual existing fixed Office renderer, with reviewed saved synthetic narrative."""
import base64
import hashlib
import json
import os
import shutil
import sqlite3
import time
import uuid
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.security import Principal
from app.store import connection
from app.workbench.data import datasets, governance
from app.workbench.data.datasets import DatasetInvalid
from app.workbench.ml.archive import build
from app.workbench.ml.report_export import export

pytest_plugins = ['tests.test_dataset_versions']


@pytest.mark.skipif(os.getenv('ML_REAL_REPORT_RENDERER') != '1', reason='explicit actual Office child qualification')
def test_actual_report_captures_fixed_source_and_environment(tmp_path, monkeypatch):
    # Preserve both the real parent execution and all original evidence bytes.
    original = next(Path('.test-runs/ml-full-vertical-fixed-20261015').glob('*/test.db')).resolve()
    source_root = original.parent / 'files'
    destination = tmp_path / 'files'
    shutil.copytree(source_root, destination)
    with sqlite3.connect(original) as source, sqlite3.connect(tmp_path / 'report.db') as target:
        source.backup(target)
        for table, column in [('wb_assets', 'path'), ('wb_outputs', 'path'), ('wb_ml_jobs', 'input_ref'), ('wb_retention_files', 'path')]:
            target.execute(f'UPDATE {table} SET {column}=replace({column},?,?)', (str(source_root), str(destination)))
        expires = target.execute('SELECT MIN(expires_at) FROM wb_data_governance_revisions').fetchone()[0]
    monkeypatch.delenv('AGENT_DATABASE_URL', raising=False)
    monkeypatch.setenv('AGENT_DB', str(tmp_path / 'report.db'))
    monkeypatch.setenv('WORKBENCH_DIR', str(destination))
    monkeypatch.setattr(governance, 'time', SimpleNamespace(time=lambda: expires-1))
    monkeypatch.setattr(datasets, 'time', SimpleNamespace(time=lambda: expires-1))
    saved = json.loads(Path('.test-runs/ml-real-reportwriter.json').read_text(encoding='utf-8'))['report']['result']
    proof = json.loads(Path('.test-runs/ml-real-vertical.json').read_text(encoding='utf-8'))
    actual_test = proof['test']
    version = proof['dataset_version']
    assert saved['review']['accepted']
    facts = {'job_ids': [actual_test['id']], 'test': actual_test['result']['test']}
    report_id = str(uuid.uuid4())
    rendered = export(report_id, version, Principal('org-a', 'writer'), saved, facts)
    assert rendered['status'] == 'generated'
    assert len(rendered['files']) == 4
    execution = rendered['execution']
    for name, encoded in execution['source'].items():
        assert hashlib.sha256(base64.b64decode(encoded, validate=True)).hexdigest() == execution['source_hashes'][name]
    assert 'app/workbench/runner.py' in execution['source']
    assert set(execution['packages']) == {'python-docx', 'python-pptx', 'openpyxl', 'xlsxwriter'}
    assert execution['fixed_plan']['sheets'][0]['rows']
    assert rendered['office_compatibility'] == 'BLOCKED_NOT_RUN_THIS_EXPORT'
    # This is fixed-tool archive integration using the saved reviewed narrative,
    # not a new Agent execution or a fresh model-training claim.
    reviewed = {**saved, 'office': rendered}
    with connection(Principal('org-a', 'writer')) as db:
        db.execute("INSERT INTO wb_ml_proposals(id,version_id,tenant,owner,request_key,request_hash,goal,status,routing,result,kind,parent_job_id,created_at) VALUES(?,?,'org-a','writer',?,'saved-evidence','archive integration','ready','{}',?,'report',?,?)",
                   (report_id, version, report_id, json.dumps(reviewed), actual_test['id'], time.time()))
    training = proof['training']
    packet = destination / 'report-archive-input.json'
    packet.write_text(json.dumps({'archive_mode': 'complete', 'parent_job_id': training['id']}), encoding='utf-8')
    archive_id = str(uuid.uuid4())
    config = json.loads(Path('.test-runs/ml-runtime-replay-20261015/pool-config-historical.json').read_text(encoding='utf-8'))
    result = build({'id': archive_id, 'tenant': 'org-a', 'owner': 'writer', 'input_ref': str(packet),
                    'plan_hash': training['plan_hash']}, SimpleNamespace(image=config['image'], config=config))
    assert result['archive']['missing_inputs'] == []
    with zipfile.ZipFile(destination / (archive_id + '.zip')) as bundle:
        prefix = 'reports/' + report_id + '/'
        manifest = json.loads(bundle.read('manifest.json'))
        for artifact in rendered['files']:
            name = prefix + artifact['name']
            assert hashlib.sha256(bundle.read(name)).hexdigest() == artifact['sha256'] == manifest['members'][name]
        assert json.loads(bundle.read(prefix + 'report.json'))['office']['execution'] == execution
    reviewed['office']['files'] = rendered['files'][:-1]
    with connection(Principal('org-a', 'writer')) as db:
        db.execute('UPDATE wb_ml_proposals SET result=? WHERE id=?', (json.dumps(reviewed), report_id))
    with pytest.raises(DatasetInvalid, match='report_archive_artifact_set_incomplete'):
        build({'id': str(uuid.uuid4()), 'tenant': 'org-a', 'owner': 'writer', 'input_ref': str(packet),
               'plan_hash': training['plan_hash']}, SimpleNamespace(image=config['image'], config=config))
    Path('.test-runs/ml-real-report-provenance.json').write_text(json.dumps(rendered, ensure_ascii=False, indent=2), encoding='utf-8')
