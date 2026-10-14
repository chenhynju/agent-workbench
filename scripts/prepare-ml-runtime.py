"""Synthetic fixed-entrypoint qualification inputs; no host fitting."""

import argparse
import base64
import hashlib
import json
import shutil
import tarfile
import uuid
import zipfile
from pathlib import Path

from app.workbench.ml.split import make_split
from tests.test_ml_core import bundles, fixture

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument('--context')
parser.add_argument('--phase', choices=['prepare', 'test', 'predict'], default='prepare')
args = parser.parse_args()
context = Path(args.context).resolve() if args.context else root / '.test-runs' / ('ml-runtime-' + uuid.uuid4().hex)
if not context.is_relative_to(root / '.test-runs') or not context.name.startswith('ml-runtime-'):
    raise ValueError('runtime_context_outside_test_root')
rows, plan = fixture()
split = make_split(rows, plan)
train, validation, test = bundles(rows, split)
if args.phase == 'prepare':
    context.mkdir(exist_ok=True)
    (context / 'ml').mkdir(exist_ok=True)
    for source in (root / 'app/workbench/ml').glob('*.py'):
        shutil.copyfile(source, context / 'ml' / source.name)
    (context / 'data').mkdir(exist_ok=True)
    for name in ('engine.py', 'contracts.py', 'readers.py'):
        shutil.copyfile(root / 'app/workbench/data' / name, context / 'data' / name)
    shutil.copyfile(root / 'app/workbench/runner.py', context / 'runner.py')
    (context / 'site').mkdir(exist_ok=True)
    extra_wheels = {}
    for wheel in (root / '.test-runs/ml-replay-wheels').glob('*.whl'):
        extra_wheels[wheel.name] = hashlib.sha256(wheel.read_bytes()).hexdigest()
        with zipfile.ZipFile(wheel) as archive:
            if any(name.startswith('/') or '..' in name.split('/') for name in archive.namelist()):
                raise ValueError('unsafe_dependency_wheel')
            archive.extractall(context / 'site')
    if len(extra_wheels) != 7:
        raise ValueError('locked_replay_dependencies_required')
    dependency_lock = json.loads((root / '.test-runs/ml-sandbox-372df0d84c464d48b3f21bd4a66e4c18/rootfs-manifest.json').read_text())
    dependency_lock['wheels'].update(extra_wheels)
    (context / 'dependency-lock.json').write_text(json.dumps(dependency_lock, indent=2), encoding='utf-8')
    source_hashes = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (context / 'ml').glob('*.py')}
    (context / 'source-hashes.json').write_text(json.dumps(source_hashes, indent=2), encoding='utf-8')
    with tarfile.open(context / 'runtime-source.tar.gz', 'w:gz', compresslevel=1) as archive:
        for name in ('ml', 'data', 'runner.py', 'site'):
            archive.add(context / name, arcname=name)
    (context / 'Dockerfile').write_text('FROM sha256:5df3bd10fba7604a5dbfc908fac5f873a398f176619a0a7d396907d58f1f110e\nCOPY ml /work/app/workbench/ml\n', encoding='utf-8')
    (context / '.dockerignore').write_text('*\n!Dockerfile\n!ml\n!ml/**\n!data\n!data/**\n!runner.py\n!site\n!site/**\n', encoding='utf-8')
    fixture_dir = root / '.test-runs/ml-vertical-temp/test_actual_cleaning_api_queue0/files'
    original = (fixture_dir / 'regression-original.csv').read_bytes()
    expected = json.loads((fixture_dir / 'dataset.json').read_text())
    cleaning_plan = {'title': '合成回归原件清洗', 'sources': [{'index': 0}], 'operations': [{'op': 'cast', 'column': c, 'dtype': 'decimal'} for c in ('x', 'y')], 'chart': 'none'}
    clean_packet = {'action': 'clean', 'cleaning_plan': cleaning_plan, 'originals': [{'suffix': '.csv', 'sha256': hashlib.sha256(original).hexdigest(), 'bytes': base64.b64encode(original).decode()}]}
    (context / 'clean-packet.json').write_text(json.dumps(clean_packet), encoding='utf-8')
    (context / 'clean-expected.json').write_text(json.dumps({'logical_hash': expected['content_hash']}), encoding='utf-8')
    packet = {'action': 'train', 'plan': plan.model_dump(mode='json'), 'split': split, 'train': train, 'validation': validation}
    (context / 'test-template.json').write_text(json.dumps({'action': 'test', 'plan': plan.model_dump(mode='json'), 'test': test}), encoding='utf-8')
    (context / 'predict-template.json').write_text(json.dumps({'action': 'predict', 'plan': plan.model_dump(mode='json'),
        'rows': [{'__wb_row_id': 'new:1', 'x': '1.5', 'category': 'unseen'}],
        'feature_dictionary': [(f.name, f.kind, f.unit) for f in plan.features]}), encoding='utf-8')
else:
    frozen = json.loads((context / 'train-output.json').read_text())
    packet = {'action': args.phase, 'plan': plan.model_dump(mode='json'),
              'frozen': frozen['frozen'], 'frozen_sha256': frozen['frozen_sha256'], 'freeze_hash': frozen['freeze_hash']}
    if args.phase == 'test':
        packet['test'] = test
    else:
        packet['rows'] = [{'__wb_row_id': 'new:1', 'x': '1.5', 'category': 'unseen'}]
        packet['feature_dictionary'] = [(f.name, f.kind, f.unit) for f in plan.features]
(context / (('train' if args.phase == 'prepare' else args.phase) + '-packet.json')).write_text(json.dumps(packet), encoding='utf-8')
print(context)
