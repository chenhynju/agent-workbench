"""Extract bounded synthetic compute evidence; never deserialize model objects."""
import base64
import gzip
import hashlib
import io
import json
import sys
from pathlib import Path

source, destination = Path(sys.argv[1]), Path(sys.argv[2])
destination.mkdir(exist_ok=True)
tasks, quality_tasks, lines = set(), set(), []
for line in source.read_text(encoding='utf-8').splitlines():
    quality = 'TORCH_QUALITY_V1:' in line
    if 'TORCH_EVIDENCE_V1:' not in line and not quality:
        lines.append(line)
        continue
    encoded = line.partition('TORCH_QUALITY_V1:' if quality else 'TORCH_EVIDENCE_V1:')[2].strip()
    if len(encoded) > 1_000_000:
        raise ValueError('compute_evidence_encoded_limit')
    with gzip.GzipFile(fileobj=io.BytesIO(base64.b64decode(encoded, validate=True))) as stream:
        content = stream.read(2_000_001)
    if len(content) > 2_000_000:
        raise ValueError('compute_evidence_expansion_limit')
    payload = json.loads(content)
    task = payload['plan']['task']
    observed = quality_tasks if quality else tasks
    if task not in {'regression', 'binary_classification', 'multiclass_classification'} or task in observed or payload['synthetic'] is not True:
        raise ValueError('compute_evidence_task_invalid')
    if quality:
        assert payload['test']['sample_count'] == len(payload['split']['parts']['test'])
        assert payload['test']['mae'] < 1 if task == 'regression' else payload['test']['f1_macro'] > .85
        (destination / (task+'-learnable.json')).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
        quality_tasks.add(task)
        lines.append('Captured learnable synthetic quality artifact: '+task)
        continue
    training, resume = payload['training'], payload['resume']
    assert hashlib.sha256(base64.b64decode(training['checkpoint'], validate=True)).hexdigest() == training['checkpoint_sha256']
    assert resume['full_model_hash'] == resume['resumed_model_hash'] and resume['curves_match']
    assert payload['test']['test']['sample_count'] == 120
    (destination / (task+'.json')).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
    tasks.add(task)
    lines.append('Captured verified synthetic compute artifact: '+task)
(destination / 'tests.log').write_text('\n'.join(lines)+'\n', encoding='utf-8')
if len(tasks) != 3:
    raise ValueError('compute_evidence_incomplete')
if len(quality_tasks) != 3:
    raise ValueError('learnable_evidence_incomplete')
print('Verified CPU model/checkpoint/metrics artifacts for all three tasks.')
