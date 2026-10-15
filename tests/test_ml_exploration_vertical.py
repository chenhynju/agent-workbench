"""Opt-in actual unlabeled API, container, archive and comparison-based replay."""
import json
import os
from pathlib import Path

import pytest

from app.workbench.ml.runtime import LocalPool
from app.workbench.ml.worker import tick
from tests.test_ml_vertical import cleaned_fixture, request

pytest_plugins = ['tests.test_dataset_versions']


@pytest.mark.skipif(os.getenv('ML_REAL_EXPLORATION') != '1', reason='requires qualified dedicated CPU pool')
@pytest.mark.parametrize('algorithm', ['kmeans', 'pca', 'isolation_forest'])
def test_actual_unlabeled_archive_and_replay(dataset_client, algorithm):
    client, root = dataset_client
    _, regression = cleaned_fixture(root)
    plan = {'dataset_ref': regression['dataset_ref'], 'goal': 'explore synthetic independent events',
            'task': 'exploration', 'sample_unit': 'one independent synthetic event',
            'features': regression['features'], 'algorithm': algorithm, 'components': 2,
            'budget': {'fits': 1, 'wall_seconds': 120, 'memory_mb': 512, 'encoded_features': 100}}
    saved = request(client, 'POST', '/api/workbench/experiments/plans', {'plan': plan}, key='unlabeled-plan')
    request(client, 'POST', f"/api/workbench/experiments/plans/{saved['id']}/confirm", {'expected_revision': 1, 'plan_hash': saved['plan_hash']})
    pool = LocalPool.from_environment()
    job = request(client, 'POST', '/api/workbench/experiments/jobs', {'plan_id': saved['id'], 'plan_hash': saved['plan_hash']}, key='unlabeled-execute')
    assert tick(pool, 'unlabeled-worker')
    explored = request(client, 'GET', f"/api/workbench/experiments/jobs/{job['id']}")
    assert explored['status'] == 'completed', explored
    assert explored['result']['fits'] == 1 and 'accuracy' not in explored['result']['exploration']
    archive = request(client, 'POST', f"/api/workbench/experiments/jobs/{job['id']}/archive", {'mode': 'complete'}, key='unlabeled-archive')
    assert tick(pool, 'unlabeled-worker')
    archived = request(client, 'GET', f"/api/workbench/experiments/jobs/{archive['id']}")
    assert archived['status'] == 'completed', archived
    replay = request(client, 'POST', f"/api/workbench/experiments/jobs/{archive['id']}/replay", key='unlabeled-replay')
    assert tick(pool, 'unlabeled-worker')
    reproduced = request(client, 'GET', f"/api/workbench/experiments/jobs/{replay['id']}")
    assert reproduced['status'] == 'completed', reproduced
    assert reproduced['result']['replay']['model_and_outputs'] == 'matched'
    Path(f'.test-runs/ml-real-{algorithm}-replay.json').write_text(json.dumps({'synthetic': True, 'exploration': explored, 'archive': archived, 'replay': reproduced}, indent=2), encoding='utf-8')
