"""Actual fits: execute only in the independent CPU image/compute CI job."""
import base64
import gzip
import json
import os

import numpy as np
import pytest

pytest.importorskip('torch', reason='requires independent torch CPU compute environment')

from app.workbench.ml.split import make_split
from app.workbench.torch.contracts import TorchPlan
from app.workbench.torch.trainer import environment, execute, infer, train, unpack
from tests.test_torch_contracts import fixture


def bundles(plan, rows):
    split = make_split(rows, plan)
    lookup = {row['__wb_row_id']: row for row in rows}
    return split, [[lookup[key] for key in split['parts'][name]] for name in ['train', 'validation', 'test']]


@pytest.mark.parametrize('task', ['regression', 'binary_classification', 'multiclass_classification'])
def test_actual_mlp_validation_holdout_new_batch_and_exact_epoch_resume(task):
    plan, rows = fixture(task)
    split, (training, validation, heldout) = bundles(plan, rows)
    full = train(plan, training, validation, split)
    paused = train(plan, training, validation, split, stop_after_epoch=3)
    resumed = train(plan, training, validation, split, resume=paused['checkpoint'], checkpoint_sha256=paused['checkpoint_sha256'])
    assert paused['status'] == 'paused' and full['status'] == resumed['status'] == 'trained'
    assert full['curves'] == resumed['curves'] and full['model_hash'] == resumed['model_hash']
    assert resumed['fits_this_attempt'] == 1
    assert full['best_epoch'] == resumed['best_epoch']
    assert set(full['baseline']) == {'dummy', 'linear'}
    tested = infer(plan, heldout, full['checkpoint'], full['checkpoint_sha256'], evaluate=True)
    assert tested['test']['sample_count'] == 120
    with pytest.raises(ValueError, match='test_membership'):
        infer(plan, training, full['checkpoint'], full['checkpoint_sha256'], evaluate=True)
    assert len(tested['predictions']) == 120
    assert np.isfinite(tested['test'][plan.primary_metric])
    new_rows = [{'__wb_row_id': 'new:1', 'x': '2.5', 'category': 'unseen'}, {'__wb_row_id': 'new:2', 'x': None, 'category': None}]
    result = infer(plan, new_rows, full['checkpoint'], full['checkpoint_sha256'])
    assert [row['row_id'] for row in result['predictions']] == ['new:1', 'new:2']
    if task == 'regression':
        assert tested['test']['mae'] < 4
    altered = TorchPlan.model_validate_json(json.dumps({**plan.model_dump(mode='json'), 'seed': 7}))
    with pytest.raises(ValueError, match='plan_mismatch'):
        unpack(full['checkpoint'], full['checkpoint_sha256'], altered)
    with pytest.raises(ValueError, match='hash_mismatch'):
        unpack(base64.b64encode(b'corrupt').decode(), full['checkpoint_sha256'], plan)
    changed = [{**row} for row in training]
    changed[0]['x'] = '12345'
    with pytest.raises(ValueError, match='input_mismatch'):
        train(plan, changed, validation, split, resume=paused['checkpoint'], checkpoint_sha256=paused['checkpoint_sha256'])
    if os.getenv('TORCH_EMIT_EVIDENCE') == '1':
        payload = {'synthetic': True, 'scope': 'isolated compute qualification, not registered tenant/API acceptance',
                   'plan': plan.model_dump(mode='json'), 'split': split, 'environment': environment(),
                   'training': full, 'test': tested, 'new_batch': result,
                   'resume': {'full_model_hash': full['model_hash'], 'resumed_model_hash': resumed['model_hash'],
                              'curves_match': full['curves'] == resumed['curves'], 'resumed_fits': resumed['fits_this_attempt']}}
        # tmpfs is unmounted after exit; transfer bounded evidence over stdout.
        content = gzip.compress(json.dumps(payload, ensure_ascii=False).encode('utf-8'))
        print('TORCH_EVIDENCE_V1:'+base64.b64encode(content).decode())


def test_preprocessing_fit_is_training_only_and_packets_reject_holdout():
    plan, rows = fixture()
    split, (training, validation, heldout) = bundles(plan, rows)
    validation[0] = {**validation[0], 'x': '100000', 'category': 'VALIDATION_ONLY'}
    result = train(plan, training, validation, split, stop_after_epoch=1)
    state = unpack(result['checkpoint'], result['checkpoint_sha256'], plan)
    assert state['preprocessing']['columns'][0]['mean'] < 10
    assert 'VALIDATION_ONLY' not in state['preprocessing']['columns'][1]['categories']
    with pytest.raises(ValueError, match='execution_fields'):
        execute({'action': 'train', 'plan': plan.model_dump(mode='json'), 'train': training, 'validation': validation, 'split': split, 'rows': heldout})
    with pytest.raises(ValueError, match='split_overlap'):
        train(plan, training, validation, {**split, 'parts': {**split['parts'], 'test': split['parts']['train']}})
    with pytest.raises(ValueError, match='cancelled'):
        train(plan, training, validation, split, heartbeat=lambda: False)


@pytest.mark.parametrize('task', ['regression', 'binary_classification', 'multiclass_classification'])
def test_mlp_learns_predeclared_simple_relationship_and_predicts_new_batch(task):
    original, rows = fixture(task)
    payload = original.model_dump(mode='json')
    payload['training'].update(epochs=30, patience=12)
    payload['model'].update(dropout=0.0)
    plan = TorchPlan.model_validate_json(json.dumps(payload))
    for row in rows:
        x = float(row['x'])
        row['y'] = str(2 * x + 5) if task == 'regression' else (
            ('yes' if x > 5 else 'no') if task == 'binary_classification'
            else ('low' if x < 3.3 else 'high' if x > 6.7 else 'medium'))
    split, (training, validation, heldout) = bundles(plan, rows)
    trained = train(plan, training, validation, split)
    tested = infer(plan, heldout, trained['checkpoint'], trained['checkpoint_sha256'], evaluate=True)
    scores = tested['test']
    assert scores['sample_count'] == len(split['parts']['test'])
    if task == 'regression':
        assert scores['mae'] < 1.0
    else:
        assert scores['f1_macro'] > .85
    new_rows = [{'__wb_row_id': 'learnable:new:1', 'x': '1.0', 'category': 'unseen'},
                {'__wb_row_id': 'learnable:new:2', 'x': '9.0', 'category': 'unseen'}]
    predicted = infer(plan, new_rows, trained['checkpoint'], trained['checkpoint_sha256'])
    assert [row['row_id'] for row in predicted['predictions']] == [row['__wb_row_id'] for row in new_rows]
    if os.getenv('TORCH_EMIT_EVIDENCE') == '1':
        evidence = {'synthetic': True, 'task': task, 'plan': plan.model_dump(mode='json'),
                    'test': scores, 'new_batch': predicted, 'best_epoch': trained['best_epoch'],
                    'validation': trained['validation'], 'baseline': trained['baseline'],
                    'model_hash': trained['model_hash'], 'split': split,
                    'scope': 'predeclared learnable synthetic sanity check, not business effectiveness'}
        content = gzip.compress(json.dumps(evidence, ensure_ascii=False).encode())
        print('TORCH_QUALITY_V1:' + base64.b64encode(content).decode())
