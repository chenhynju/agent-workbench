"""Continue the saved, actually LLM-planned and user-confirmed synthetic plan."""
import json
import os
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api import app
from app.workbench.ml.runtime import LocalPool
from app.workbench.ml.worker import tick
from tests.test_bridge import SECRET
from tests.test_ml_vertical import request


@pytest.mark.skipif(os.getenv('ML_REAL_TEAM_EXECUTION') != '1', reason='requires saved actual team plan and qualified CPU pool')
def test_saved_real_team_plan_to_actual_training_and_test(tmp_path, monkeypatch):
    evidence = json.loads(Path('.test-runs/ml-real-complete-plan.json').read_text(encoding='utf-8'))
    assert evidence['proposal']['status'] == 'ready' and evidence['proposal']['result']['review']['accepted']
    saved = evidence['confirmed']
    original = next(Path('.test-runs/ml-complete-plan-governed-20261015').glob('*/test.db')).resolve()
    with sqlite3.connect(original) as source, sqlite3.connect(tmp_path / 'execution.db') as target:
        source.backup(target)
    monkeypatch.delenv('AGENT_DATABASE_URL', raising=False)
    monkeypatch.setenv('AGENT_DB', str(tmp_path / 'execution.db'))
    monkeypatch.setenv('WORKBENCH_DIR', str(original.parent / 'files'))
    monkeypatch.setenv('AGENT_AUTH_MODE', 'bridge')
    monkeypatch.setenv('AGENT_BRIDGE_SECRET', SECRET)
    pool = LocalPool.from_environment()
    with TestClient(app) as client:
        job = request(client, 'POST', '/api/workbench/experiments/jobs', {'plan_id': saved['id'], 'plan_hash': saved['confirmed_hash']}, key='actual-team-train')
        assert tick(pool, 'actual-team-cpu-worker')
        trained = request(client, 'GET', f"/api/workbench/experiments/jobs/{job['id']}")
        assert trained['status'] == 'completed', trained
        assert 2 <= trained['result']['fits'] <= 4
        frozen = trained['result']['freeze_hash']
        independent = request(client, 'POST', f"/api/workbench/experiments/jobs/{job['id']}/finalize", {'freeze_hash': frozen}, key='actual-team-test')
        assert tick(pool, 'actual-team-cpu-worker')
        tested = request(client, 'GET', f"/api/workbench/experiments/jobs/{independent['id']}")
        assert tested['status'] == 'completed', tested
        assert tested['result']['test']['sample_count'] >= 20
        assert tested['result']['test']['mae'] < trained['result']['validation']['dummy']['mae'] * .1
    Path('.test-runs/ml-real-team-execution.json').write_text(json.dumps({'synthetic': True, 'proposal_id': evidence['proposal']['id'], 'confirmed_hash': saved['confirmed_hash'], 'training': trained, 'test': tested}, ensure_ascii=False, indent=2), encoding='utf-8')
