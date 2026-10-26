"""Complete executable-registry matrix; run only in isolated compute CI."""
import base64
import gzip
import hashlib
import json
import os

import numpy as np
import pytest

pytest.importorskip('sklearn')

from app.workbench.ml.contracts import ExperimentPlan, ExplorationPlan
from app.workbench.ml.entrypoint import execute
from app.workbench.ml.explore import explore
from app.workbench.ml.registry import catalog
from app.workbench.ml.split import make_split
from tests.test_ml_core import bundles, fixture

TASKS = ['regression', 'binary_classification', 'multiclass_classification']
MATRIX = [(task, item['id']) for item in catalog() for task in TASKS
          if item['task'] == 'both' or item['task'] == ('regression' if task == 'regression' else 'classification')]


def emit(payload):
    if os.getenv('ML_EMIT_COVERAGE') == '1':
        content = gzip.compress(json.dumps(payload, ensure_ascii=False, allow_nan=False).encode())
        print('ML_COVERAGE_V1:' + base64.b64encode(content).decode())


def synthetic(task):
    rows, original = fixture(task)
    rng = np.random.default_rng(601)
    values = rng.uniform(-3, 3, (600, 2))
    for row, (x, z) in zip(rows, values):
        row.update(x=str(x), category=str(z), target=str(3 * x + .1 * z) if task == 'regression'
                   else ('yes' if x > 0 else 'no') if task == 'binary_classification'
                   else ('low' if x < -1 else 'high' if x > 1 else 'middle'))
    payload = original.model_dump(mode='json')
    payload['features'][1]['kind'] = 'numeric'
    return rows, payload


def compact(scores):
    return {key: value for key, value in scores.items() if key != 'errors'}


@pytest.mark.parametrize('task,algorithm', MATRIX, ids=[f'{t}--{a}' for t, a in MATRIX])
def test_every_supervised_algorithm_fixed_train_freeze_test_predict(task, algorithm):
    rows, payload = synthetic(task)
    payload['candidates'] = [{'algorithm': algorithm}]
    plan = ExperimentPlan.model_validate(payload)
    split = make_split(rows, plan)
    training, validation, heldout = bundles(rows, split)
    trained = execute({'action': 'train', 'plan': plan.model_dump(mode='json'), 'split': split,
                       'train': training, 'validation': validation})
    assert trained['fits'] == 2
    # On this deliberately simple learnable fixture, every real candidate must
    # win naturally. Never override product validation selection to force a fit.
    assert trained['selected'] == algorithm, trained['validation']
    sealed = {key: trained[key] for key in ('frozen', 'frozen_sha256', 'freeze_hash')}
    tested = execute({'action': 'test', 'plan': plan.model_dump(mode='json'), 'test': heldout, **sealed})['test']
    new = [{'__wb_row_id': 'new:1', 'x': '-2.5', 'category': '.1'},
           {'__wb_row_id': 'new:2', 'x': '2.5', 'category': '-.1'}]
    predicted = execute({'action': 'predict', 'plan': plan.model_dump(mode='json'), 'rows': new,
                         'feature_dictionary': [(f.name, f.kind, f.unit) for f in plan.features], **sealed})['predictions']
    # Stratification rounds within each class; use the sealed manifest rather
    # than assuming exactly 20% when class counts are indivisible.
    assert tested['sample_count'] == len(heldout) == len(tested['errors'])
    assert {row['row_id'] for row in tested['errors']} == set(split['parts']['test'])
    assert np.isfinite(tested[plan.primary_metric])
    assert [row['row_id'] for row in predicted] == ['new:1', 'new:2']
    # Acceptance-fixture sanity checks, not business-quality promises.
    if task == 'regression':
        assert tested['mae'] < 2
        assert all(np.isfinite(row['prediction']) for row in predicted)
    else:
        assert tested['f1_macro'] > .75
        assert all(row['prediction'] in {'yes', 'no', 'low', 'middle', 'high'} for row in predicted)
    emit({'case': f'{task}--{algorithm}', 'status': 'PASS', 'synthetic': True, 'task': task,
          'algorithm': algorithm, 'selected': trained['selected'], 'fits': trained['fits'],
          'plan': plan.model_dump(mode='json'), 'split': split,
          'dataset_sha256': hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest(),
          'fixture_rows': rows if algorithm == 'linear' else None,
          'validation': {key: compact(value) for key, value in trained['validation'].items()},
          'test': compact(tested), 'test_error_sample': tested['errors'][:5], 'new_batch': predicted,
          'model_hash': trained['model_hash'], 'freeze_hash': trained['freeze_hash']})


EXPLORATION = [item['id'] for item in catalog() if item['task'] == 'exploration']


@pytest.mark.parametrize('algorithm', EXPLORATION)
def test_every_exploration_algorithm_fixed_packet_and_real_output(algorithm):
    rng = np.random.default_rng(19)
    x = rng.uniform(-.15, .15, (120, 3)) + np.repeat([0., 3., 6.], 40)[:, None]
    if algorithm == 'fast_ica':
        x = rng.laplace(size=(120, 3)) @ np.array([[1., .2, .1], [.1, 1., .3], [.2, .4, 1.]])
    _, base = fixture()
    features = [{**base.features[0].model_dump(mode='json'), 'name': f'x{i}'} for i in range(3)]
    plan = ExplorationPlan.model_validate({'dataset_ref': base.dataset_ref.model_dump(mode='json'),
        'goal': 'synthetic full-registry qualification', 'sample_unit': 'generated observation',
        'features': features, 'algorithm': algorithm,
        'components': 3 if algorithm in {'kmeans', 'gmm', 'agglomerative', 'spectral'} else 2})
    rows = [{'__wb_row_id': f'coverage:{i}', **{f'x{j}': str(value) for j, value in enumerate(row)}}
            for i, row in enumerate(x)]
    output = execute({'action': 'explore', 'plan': plan.model_dump(mode='json'), 'rows': rows})
    result = output['exploration']
    assert output['fits'] == 1 and output['row_ids'] == [row['__wb_row_id'] for row in rows]
    assert hashlib.sha256(base64.b64decode(output['frozen'], validate=True)).hexdigest() == output['frozen_sha256']
    assert result['algorithm'] == algorithm
    assert not {'accuracy', 'precision', 'recall', 'f1', 'roc_auc'} & result.keys()
    if 'labels' in result:
        assert len(result['labels']) == len(rows)
        assert len(set(result['labels']) - {-1}) == 3
    elif 'projection' in result:
        assert np.asarray(result['projection']).shape == (120, 2)
        assert np.isfinite(result['projection']).all()
    else:
        assert len(result['scores']) == 120 and len(result['flags']) == 120
        assert np.isfinite(result['scores']).all()
    # Direct fitted estimator verification distinguishes real transform/predict
    # support from transductive algorithms. Public exploration prediction is not implemented.
    direct, model = explore(x, algorithm, components=plan.components, return_model=True)
    operation = 'none'
    if algorithm in {'kmeans', 'gmm', 'isolation_forest'}:
        assert len(model.predict(x[:2])) == 2
        operation = 'predict'
    elif algorithm in {'pca', 'truncated_svd', 'kernel_pca', 'fast_ica'}:
        assert np.isfinite(model.transform(x[:2])).all()
        operation = 'transform'
    else:
        assert not hasattr(model, 'predict')
    summary = {key: value for key, value in result.items() if key not in {'labels', 'projection', 'scores', 'flags', 'probabilities'}}
    emit({'case': f'exploration--{algorithm}', 'status': 'PASS', 'synthetic': True,
          'task': 'exploration', 'algorithm': algorithm, 'plan': plan.model_dump(mode='json'),
          'row_count': len(rows), 'result': summary, 'estimator_new_data_operation': operation,
          'public_exploration_prediction': False, 'frozen_sha256': output['frozen_sha256'],
          'sample': {key: value[:5] for key, value in result.items() if key in {'labels', 'projection', 'scores', 'flags'}},
          'fixture_rows': rows})
