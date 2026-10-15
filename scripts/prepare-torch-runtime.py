"""Prepare an offline CPU image context; no imports of torch or host fitting."""
import hashlib
import json
import shutil
import sys
import tarfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
context = root / '.test-runs/ml-runtime-torch-20261015'
context.mkdir(exist_ok=True)
site = root / '.test-runs/torch-cpu-site-20261015'
if not (site / 'torch/__init__.py').is_file():
    raise ValueError('locked_cpu_torch_staging_required')
runtime = context / 'runtime/work'
for name in ['app/workbench/ml', 'app/workbench/torch']:
    target = runtime / name
    target.mkdir(parents=True, exist_ok=True)
    for source in (root / name).glob('*.py'):
        shutil.copyfile(source, target / source.name)
(runtime / 'tests').mkdir(exist_ok=True)
(runtime / 'tests/__init__.py').write_text('', encoding='utf-8')
for name in ['test_torch_contracts.py', 'test_torch_core.py']:
    shutil.copyfile(root / 'tests' / name, runtime / 'tests' / name)
shutil.copyfile(root / 'requirements-torch-cpu.lock', context / 'requirements-torch-cpu.lock')
manifest = {p.relative_to(context / 'runtime').as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (context / 'runtime').rglob('*.py')}
(context / 'source-hashes.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
if '--code-only' not in sys.argv:
    with tarfile.open(context / 'torch-source.tar.gz', 'w:gz', compresslevel=1) as archive:
        archive.add(context / 'runtime', arcname='runtime', filter=lambda info: None if '__pycache__' in info.name else info)
        archive.add(site, arcname='runtime/opt/site', filter=lambda info: None if '__pycache__' in info.name or info.name.endswith('.pyc') else info)
with tarfile.open(context / 'torch-code.tar.gz', 'w:gz', compresslevel=1) as archive:
    archive.add(context / 'runtime', arcname='runtime', filter=lambda info: None if '__pycache__' in info.name else info)
print(context)
