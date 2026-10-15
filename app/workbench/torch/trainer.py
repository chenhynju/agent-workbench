"""Fixed CPU trainer. Run only in the qualified Torch pool; no HTTP/DB access."""
import base64
import copy
import hashlib
import io
import json
import random
import statistics
import sys
import time
from pathlib import Path

import numpy as np
import sklearn
import torch
from sklearn.metrics import (
    average_precision_score,
    confusion_matrix,
    f1_score,
    mean_absolute_error,
    root_mean_squared_error,
)
from torch import nn
from torch.utils.data import DataLoader, TensorDataset

from app.workbench.ml.contracts import digest
from app.workbench.ml.train import select
from app.workbench.torch import preprocessing
from app.workbench.torch.contracts import TorchPlan


def environment():
    files = ['contracts.py', 'preprocessing.py', 'trainer.py']
    return {'torch': str(torch.__version__), 'numpy': str(np.__version__), 'sklearn': str(sklearn.__version__),
            'python': list(sys.version_info[:3]), 'device': 'cpu',
            'source': {name: hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest() for name in files}}


def build(plan, state):
    width = state['preprocessing']['width']
    output = len(state['classes']) if plan.task == 'multiclass_classification' else 1
    layers = []
    for hidden in plan.model.hidden_dims:
        layers += [nn.Linear(width, hidden), nn.ReLU(), nn.Dropout(plan.model.dropout)]
        width = hidden
    layers.append(nn.Linear(width, output))
    model = nn.Sequential(*layers)
    if sum(parameter.numel() for parameter in model.parameters()) > 100000:
        raise ValueError('torch_parameter_limit')
    return model


def targets(rows, plan, state, scaled=False):
    if any(row.get(plan.target) is None for row in rows):
        raise ValueError('missing_label_in_bundle')
    if plan.task == 'regression':
        y = np.asarray([preprocessing.numeric(row[plan.target]) for row in rows], dtype=np.float32)
        return (y-state['target_mean'])/state['target_scale'] if scaled else y
    lookup = {name: index for index, name in enumerate(state['classes'])}
    if any(str(row[plan.target]) not in lookup for row in rows):
        raise ValueError('torch_unknown_label')
    return np.asarray([lookup[str(row[plan.target])] for row in rows], dtype=np.int64)


def predictions(model, values, plan, state):
    model.eval()
    with torch.no_grad():
        raw = model(torch.from_numpy(values))
        if not torch.isfinite(raw).all():
            raise ValueError('torch_nonfinite_prediction')
        if plan.task == 'regression':
            return raw[:, 0].numpy()*state['target_scale']+state['target_mean'], None
        if plan.task == 'binary_classification':
            probabilities = torch.sigmoid(raw[:, 0]).numpy()
            return (probabilities >= .5).astype(np.int64), probabilities
        probabilities = torch.softmax(raw, dim=1).numpy()
        return np.argmax(probabilities, axis=1), probabilities


def metrics(model, rows, plan, state):
    expected = targets(rows, plan, state)
    predicted, probabilities = predictions(model, preprocessing.transform(rows, state['preprocessing']), plan, state)
    result = {'sample_count': len(rows)}
    if plan.task == 'regression':
        result.update(mae=float(mean_absolute_error(expected, predicted)), rmse=float(root_mean_squared_error(expected, predicted)))
    else:
        result.update(f1_macro=float(f1_score(expected, predicted, average='macro', zero_division=0)),
                      confusion_matrix=confusion_matrix(expected, predicted, labels=list(range(len(state['classes'])))).tolist(),
                      classes=state['classes'])
        if plan.task == 'binary_classification':
            result['average_precision'] = float(average_precision_score(expected, probabilities))
    if not np.isfinite(result[plan.primary_metric]):
        raise ValueError('torch_nonfinite_metric')
    return result


def pack(state):
    stream = io.BytesIO()
    torch.save(state, stream)
    content = stream.getvalue()
    if len(content) > 8_000_000:
        raise ValueError('torch_checkpoint_size_limit')
    return {'checkpoint': base64.b64encode(content).decode(), 'checkpoint_sha256': hashlib.sha256(content).hexdigest()}


def unpack(encoded, checksum, plan, split_hash=None):
    if not isinstance(encoded, str) or len(encoded) > 11_000_000:
        raise ValueError('torch_checkpoint_size_limit')
    content = base64.b64decode(encoded, validate=True)
    if len(content) > 8_000_000 or hashlib.sha256(content).hexdigest() != checksum:
        raise ValueError('torch_checkpoint_hash_mismatch')
    # Only controller-bound, service-generated checkpoints may reach this helper.
    state = torch.load(io.BytesIO(content), map_location='cpu', weights_only=True)
    if state.get('schema_version') != 1 or state.get('plan_hash') != plan.digest():
        raise ValueError('torch_checkpoint_plan_mismatch')
    if split_hash and state.get('split_hash') != split_hash:
        raise ValueError('torch_checkpoint_split_mismatch')
    if state.get('environment') != environment():
        raise ValueError('torch_checkpoint_environment_mismatch')
    if not 1 <= state['epoch'] <= plan.training.epochs:
        raise ValueError('torch_checkpoint_epoch_invalid')
    return state


def tuple_tree(value):
    return tuple(tuple_tree(item) for item in value) if isinstance(value, list) else value


def train(plan, training_rows, validation_rows, split, *, resume=None, checkpoint_sha256=None, stop_after_epoch=None, heartbeat=lambda: True):
    plan = TorchPlan.model_validate_json(plan.model_dump_json())
    plan.confirmable()
    if split.get('plan_hash') != plan.digest():
        raise ValueError('torch_split_plan_mismatch')
    for name, rows in [('train', training_rows), ('validation', validation_rows)]:
        if not 20 <= len(rows) <= 5000 or sorted(r['__wb_row_id'] for r in rows) != sorted(split['parts'][name]):
            raise ValueError('torch_split_membership_mismatch')
    if set(split['parts']['train']) & set(split['parts']['validation']) or (set(split['parts']['train']) | set(split['parts']['validation'])) & set(split['parts']['test']):
        raise ValueError('torch_split_overlap')
    if stop_after_epoch is not None and (type(stop_after_epoch) is not int or not 1 <= stop_after_epoch <= plan.training.epochs):
        raise ValueError('torch_checkpoint_boundary_invalid')
    started = time.monotonic()
    cpu_started = time.process_time()
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    torch.manual_seed(plan.seed)
    random.seed(plan.seed)
    np.random.seed(plan.seed)
    generator = torch.Generator().manual_seed(plan.seed)
    input_hash = digest({'train': training_rows, 'validation': validation_rows})
    if resume:
        state = unpack(resume, checkpoint_sha256, plan, split['hash'])
        if state['input_hash'] != input_hash:
            raise ValueError('torch_checkpoint_input_mismatch')
    else:
        transform = preprocessing.fit(training_rows, plan)
        classes = sorted({str(row[plan.target]) for row in training_rows}) if plan.task != 'regression' else []
        if plan.task == 'binary_classification':
            if len(classes) != 2 or plan.positive_label not in classes:
                raise ValueError('binary_label_contract')
            classes = [label for label in classes if label != plan.positive_label]+[plan.positive_label]
        elif plan.task == 'multiclass_classification' and not 3 <= len(classes) <= 50:
            raise ValueError('multiclass_label_contract')
        target_values = [preprocessing.numeric(row[plan.target]) for row in training_rows] if plan.task == 'regression' else [0.0]
        baseline = select(training_rows, validation_rows, plan.baseline_plan(), split['hash'])
        baseline_summary = {name: {key: value for key, value in score.items() if key != 'errors'}
                            for name, score in baseline.validation.items()}
        state = {'schema_version': 1, 'plan_hash': plan.digest(), 'split_hash': split['hash'], 'environment': environment(),
                 'input_hash': input_hash,
                 'test_row_ids': split['parts']['test'],
                 'preprocessing': transform, 'classes': classes, 'target_mean': statistics.mean(target_values),
                 'target_scale': statistics.pstdev(target_values) or 1.0, 'epoch': 0, 'best_epoch': 0,
                 'best_metric': None, 'bad_epochs': 0, 'curves': [], 'baseline': baseline_summary,
                 'baseline_selected': baseline.selected, 'early_stopped': False}
    model = build(plan, state)
    options = plan.training
    optimizer_type = torch.optim.Adam if options.optimizer == 'adam' else torch.optim.SGD
    optimizer = optimizer_type(model.parameters(), lr=options.learning_rate, weight_decay=options.weight_decay)
    if resume:
        model.load_state_dict(state['model'])
        optimizer.load_state_dict(state['optimizer'])
        torch.set_rng_state(state['torch_rng'])
        generator.set_state(state['loader_rng'])
        random.setstate(tuple_tree(state['python_rng']))
        numpy_rng = state['numpy_rng']
        np.random.set_state((numpy_rng[0], np.asarray(numpy_rng[1], dtype=np.uint32), *numpy_rng[2:]))
    x = preprocessing.transform(training_rows, state['preprocessing'])
    y = targets(training_rows, plan, state, scaled=True)
    data = TensorDataset(torch.from_numpy(x), torch.from_numpy(y))
    loader = DataLoader(data, batch_size=options.batch_size, shuffle=True, generator=generator, num_workers=0, drop_last=False)
    loss_fn = nn.MSELoss() if plan.task == 'regression' else nn.BCEWithLogitsLoss() if plan.task == 'binary_classification' else nn.CrossEntropyLoss()
    for epoch in range(state['epoch']+1, options.epochs+1):
        if state['early_stopped']:
            break
        model.train()
        total, count = 0.0, 0
        for batch_x, batch_y in loader:
            if not heartbeat():
                raise ValueError('torch_cancelled')
            if time.monotonic()-started > plan.budget.wall_seconds:
                raise ValueError('torch_wall_budget_exceeded')
            optimizer.zero_grad(set_to_none=True)
            output = model(batch_x)
            loss = loss_fn(output if plan.task == 'multiclass_classification' else output[:, 0], batch_y if plan.task == 'multiclass_classification' else batch_y.float())
            if not torch.isfinite(loss):
                raise ValueError('torch_nonfinite_loss')
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), options.gradient_clip, error_if_nonfinite=True)
            optimizer.step()
            total += float(loss.detach())*len(batch_x)
            count += len(batch_x)
        scores = metrics(model, validation_rows, plan, state)
        value = scores[plan.primary_metric]
        improved = state['best_metric'] is None or (value < state['best_metric'] if plan.task == 'regression' else value > state['best_metric'])
        if improved:
            state.update(best_metric=value, best_epoch=epoch, best_model=copy.deepcopy(model.state_dict()), best_validation=scores, bad_epochs=0)
        else:
            state['bad_epochs'] += 1
        state['epoch'] = epoch
        state['curves'].append({'epoch': epoch, 'train_loss': total/count, 'train_samples': count, 'validation': scores})
        state['early_stopped'] = state['bad_epochs'] >= options.patience
        if stop_after_epoch is not None and epoch >= stop_after_epoch:
            break
    numpy_state = np.random.get_state()
    state.update(model=model.state_dict(), optimizer=optimizer.state_dict(), torch_rng=torch.get_rng_state(),
                 loader_rng=generator.get_state(), python_rng=random.getstate(),
                 numpy_rng=[numpy_state[0], numpy_state[1].tolist(), *numpy_state[2:]])
    model_hash = digest({'weights': {name: tensor.tolist() for name, tensor in state['best_model'].items()},
                         'preprocessing': state['preprocessing'], 'classes': state['classes'], 'plan_hash': plan.digest(),
                         'target_mean': state['target_mean'], 'target_scale': state['target_scale'], 'input_hash': input_hash})
    return {**pack(state), 'model_hash': model_hash, 'split_hash': split['hash'], 'plan_hash': plan.digest(),
            'best_epoch': state['best_epoch'], 'completed_epoch': state['epoch'], 'curves': state['curves'],
            'validation': state['best_validation'], 'baseline': state['baseline'], 'baseline_selected': state['baseline_selected'],
            'fits': 3, 'fits_this_attempt': 1 if resume else 3,
            'cpu_seconds': time.process_time()-cpu_started, 'wall_seconds': time.monotonic()-started,
            'resume_boundary': 'epoch',
            'status': 'paused' if state['epoch'] < options.epochs and not state['early_stopped'] else 'trained'}


def infer(plan, rows, checkpoint, checksum, *, evaluate=False):
    cpu_started, started = time.process_time(), time.monotonic()
    plan = TorchPlan.model_validate_json(plan.model_dump_json())
    plan.confirmable()
    state = unpack(checkpoint, checksum, plan)
    if evaluate and sorted(row.get('__wb_row_id', '') for row in rows) != sorted(state['test_row_ids']):
        raise ValueError('torch_independent_test_membership_mismatch')
    model = build(plan, state)
    model.load_state_dict(state['best_model'])
    values = preprocessing.transform(rows, state['preprocessing'])
    predicted, _ = predictions(model, values, plan, state)
    result = {'best_epoch': state['best_epoch'], 'predictions': [
        {'row_id': row['__wb_row_id'], 'prediction': float(value) if plan.task == 'regression' else state['classes'][int(value)]}
        for row, value in zip(rows, predicted)]}
    if evaluate:
        result['test'] = metrics(model, rows, plan, state)
    result.update(cpu_seconds=time.process_time()-cpu_started, wall_seconds=time.monotonic()-started)
    return result


def execute(packet):
    # Deliberately a fixed entrypoint, never eval/import of user-authored code.
    allowed = {'action', 'plan', 'train', 'validation', 'split', 'rows', 'checkpoint', 'checkpoint_sha256', 'stop_after_epoch'}
    if set(packet)-allowed:
        raise ValueError('unknown_torch_execution_field')
    plan = TorchPlan.model_validate_json(json.dumps(packet['plan']))
    if packet['action'] in {'train', 'resume'}:
        if 'rows' in packet or packet['action'] == 'train' and 'checkpoint' in packet:
            raise ValueError('torch_training_packet_contains_holdout_or_checkpoint')
        if packet['action'] == 'resume' and not packet.get('checkpoint'):
            raise ValueError('torch_resume_checkpoint_required')
        return train(plan, packet['train'], packet['validation'], packet['split'], resume=packet.get('checkpoint'),
                     checkpoint_sha256=packet.get('checkpoint_sha256'), stop_after_epoch=packet.get('stop_after_epoch'))
    if packet['action'] not in {'test', 'predict'} or any(key in packet for key in ('train', 'validation', 'stop_after_epoch')):
        raise ValueError('invalid_torch_evaluation_packet')
    return infer(plan, packet['rows'], packet['checkpoint'], packet['checkpoint_sha256'], evaluate=packet['action'] == 'test')


if __name__ == '__main__':
    import sys
    packet_path = Path('/input/packet.json')
    if packet_path.stat().st_size > 20_000_000:
        raise ValueError('torch_input_size_limit')
    result = execute(json.loads(packet_path.read_bytes()))
    sys.stdout.write(json.dumps(result, ensure_ascii=False, allow_nan=False))
