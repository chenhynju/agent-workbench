"""Copy only synthetic ML inputs/source into a reviewable container context."""

import shutil
import uuid
from pathlib import Path

root = Path(__file__).resolve().parents[1]
context = root / '.test-runs' / ('ml-sandbox-' + uuid.uuid4().hex)
context.mkdir(parents=True)
for name in ('app/__init__.py', 'app/workbench/__init__.py', 'tests/__init__.py',
             'tests/test_ml_core.py', 'requirements-ml.lock', 'requirements-ml-test.lock'):
    target = context / name
    target.parent.mkdir(parents=True, exist_ok=True)
    source = root / name
    if source.exists():
        shutil.copyfile(source, target)
    else:
        target.touch()
for source in (root / 'app/workbench/ml').glob('*.py'):
    target = context / 'app/workbench/ml' / source.name
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)
shutil.copyfile(root / 'scripts/ml-sandbox-probe.py', context / 'probe.py')
(context / '.dockerignore').write_text('wheels\n*.log\n*-manifest.json\nimage-id.txt\ncontainer-inspect.json\nevidence.tar.gz\n', encoding='utf-8')
(context / 'Dockerfile').write_text('''FROM python:3.12.10-slim
WORKDIR /work
COPY requirements-ml.lock requirements-ml-test.lock ./
RUN pip install --no-cache-dir -r requirements-ml-test.lock
COPY app ./app
COPY tests ./tests
COPY probe.py ./probe.py
ENV OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 PYTHONHASHSEED=42 PYTHONDONTWRITEBYTECODE=1
USER 65534:65534
CMD ["python", "probe.py"]
''', encoding='utf-8')
print(context)
