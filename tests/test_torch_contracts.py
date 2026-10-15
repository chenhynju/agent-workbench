"""No torch dependency or fitting in the control/Office environment."""
import json
import subprocess
import sys

import pytest
from pydantic import ValidationError

from app.workbench.ml.contracts import parse_plan
from app.workbench.ml.split import make_split
from app.workbench.torch.contracts import TorchPlan, validate_execution_packet


def fixture(task='regression'):
    reference = {'version_id': 'synthetic-control-only', **{name: 'a'*64 for name in ['logical_hash', 'file_sha256', 'schema_hash', 'governance_hash']}}
    value = {'dataset_ref': reference, 'engine': 'torch', 'goal': 'small synthetic controlled MLP', 'task': task,
             'target': 'y', 'target_unit': 'CNY' if task == 'regression' else None, 'label_definition': 'observed synthetic outcome',
             'sample_unit': 'one independent event', 'prediction_time': 'before outcome',
             'features': [{'name': 'x', 'kind': 'numeric', 'available_at': 'before_prediction', 'privacy': 'internal'},
                          {'name': 'category', 'kind': 'categorical', 'available_at': 'before_prediction', 'privacy': 'internal'}],
             'split': {'strategy': 'random'}, 'primary_metric': 'mae' if task == 'regression' else 'f1_macro',
             'training': {'epochs': 12, 'patience': 12}, 'model': {'hidden_dims': [16], 'dropout': 0.1}}
    if task == 'binary_classification':
        value['positive_label'] = 'yes'
    plan = TorchPlan.model_validate_json(json.dumps(value))
    rows = [{'__wb_row_id': f'0:{i+2:04d}', 'x': str((i % 100)/10), 'category': 'a' if i % 2 else 'b',
             'y': str((i % 100)*.2+5) if task == 'regression' else ('yes' if i % 3 else 'no') if task == 'binary_classification' else ['low', 'medium', 'high'][i % 3]}
            for i in range(600)]
    return plan, rows


def test_torch_parse_freeze_and_existing_split_contract():
    plan, rows = fixture()
    restored = parse_plan(plan.model_dump_json())
    assert isinstance(restored, TorchPlan)
    assert restored.confirmable() == plan.digest()
    split = make_split(rows, restored)
    assert split['plan_hash'] == plan.digest()
    assert [len(split['parts'][key]) for key in ['train', 'validation', 'test']] == [360, 120, 120]
    assert restored.baseline_plan().resource_profile == 'local-cpu-development-v1'


@pytest.mark.parametrize('change', [
    {'resource_profile': 'gpu'}, {'model': {'hidden_dims': [1024]}},
    {'training': {'num_workers': 2}}, {'training': {'epochs': 100}},
    {'budget': {'fits': 2}}, {'model': {'dropout': float('nan')}},
    {'loss': 'arbitrary_import'}, {'candidates': [{'algorithm': 'tree'}]},
])
def test_reject_unqualified_or_unbounded_torch_options(change):
    plan, _ = fixture()
    with pytest.raises((ValidationError, ValueError)):
        TorchPlan.model_validate({**plan.model_dump(), **change})


def test_control_plane_does_not_import_torch_framework():
    code = "import sys; from app.workbench.torch.contracts import TorchPlan; assert 'torch' not in sys.modules"
    result = subprocess.run([sys.executable, '-c', code], capture_output=True, timeout=30)
    assert result.returncode == 0, result.stderr.decode(errors='replace')


@pytest.mark.parametrize('action', ['train', 'resume', 'test', 'predict'])
def test_execution_actions_accept_only_their_own_complete_fields(action):
    plan, rows = fixture()
    packet = {'action': action, 'plan': plan.model_dump(mode='json')}
    if action in {'train', 'resume'}:
        packet.update(train=rows[:360], validation=rows[360:480], split=make_split(rows, plan), stop_after_epoch=1)
    else:
        packet['rows'] = rows[480:]
    if action != 'train':
        packet.update(checkpoint='structural-validation-only', checkpoint_sha256='a'*64)
    assert validate_execution_packet(packet).digest() == plan.digest()
    for field in packet.keys() - {'stop_after_epoch'}:
        with pytest.raises(ValueError):
            validate_execution_packet({key: value for key, value in packet.items() if key != field})
    for field in {'train', 'validation', 'split', 'rows', 'checkpoint', 'checkpoint_sha256', 'arbitrary_code'} - packet.keys():
        with pytest.raises(ValueError, match='execution_fields'):
            validate_execution_packet({**packet, field: None})


@pytest.mark.parametrize('boundary', [None, True, 0, -1, 13, 1.5, '1'])
def test_execution_rejects_invalid_epoch_boundary(boundary):
    plan, rows = fixture()
    with pytest.raises(ValueError, match='epoch_boundary'):
        validate_execution_packet({'action': 'train', 'plan': plan.model_dump(mode='json'),
                                   'train': rows[:360], 'validation': rows[360:480],
                                   'split': make_split(rows, plan), 'stop_after_epoch': boundary})


@pytest.mark.parametrize('checkpoint,checksum', [('', 'a'*64), (None, 'a'*64), ('x', None), ('x', 'A'*64), ('x', 'a'*63)])
def test_execution_rejects_invalid_checkpoint_envelope(checkpoint, checksum):
    plan, rows = fixture()
    with pytest.raises(ValueError, match='checkpoint'):
        validate_execution_packet({'action': 'predict', 'plan': plan.model_dump(mode='json'),
                                   'rows': rows[:2], 'checkpoint': checkpoint, 'checkpoint_sha256': checksum})
