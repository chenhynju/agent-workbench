"""WSL offline image assembly: system Python + locked Linux wheels only."""

import email.parser
import hashlib
import json
import re
import shutil
import subprocess
import sys
import sysconfig
import zipfile
from pathlib import Path

context = Path(sys.argv[1]).resolve()
if not str(context).startswith('/mnt/d/appspace/agent-workbench/.test-runs/ml-sandbox-'):
    raise ValueError('context_outside_test_workspace')
rootfs = context / 'rootfs'
rootfs.mkdir(exist_ok=True)
stdlib = Path(sysconfig.get_paths()['stdlib'])
if stdlib != Path('/usr/lib/python3.12'):
    raise ValueError('unexpected_system_python')
shutil.copytree(stdlib, rootfs / 'usr/lib/python3.12',
                ignore=shutil.ignore_patterns('__pycache__', 'dist-packages', 'site-packages'), dirs_exist_ok=True)
binary = Path(sys.executable).resolve()
target = rootfs / 'usr/bin/python3.12'
target.parent.mkdir(parents=True, exist_ok=True)
shutil.copyfile(binary, target)
target.chmod(0o755)
site = rootfs / 'opt/site'
site.mkdir(parents=True, exist_ok=True)
wheels = sorted((context / 'wheels').glob('*.whl'))
expected = {}
for lock in ('requirements-ml.lock', 'requirements-ml-test.lock'):
    for line in (context / lock).read_text().splitlines():
        if '==' in line and not line.startswith('#'):
            name, version = line.strip().split('==')
            expected[name.lower().replace('_', '-')] = version
if len(wheels) != len(expected):
    raise ValueError('complete_locked_wheel_set_required')
seen = set()
for wheel in wheels:
    with zipfile.ZipFile(wheel) as archive:
        metadata_files = [name for name in archive.namelist() if name.endswith('.dist-info/METADATA')]
        if len(metadata_files) != 1:
            raise ValueError('invalid_wheel_metadata')
        metadata = email.parser.BytesParser().parsebytes(archive.read(metadata_files[0]))
        name = metadata['Name'].lower().replace('_', '-')
        if name in seen or expected.get(name) != metadata['Version']:
            raise ValueError('wheel_lock_mismatch')
        seen.add(name)
        for item in archive.infolist():
            relative = Path(item.filename)
            if relative.is_absolute() or '..' in relative.parts:
                raise ValueError('unsafe_wheel_path')
            if item.is_dir():
                continue
            if any(part.endswith('.data') for part in relative.parts):
                raise ValueError('wheel_data_mapping_requires_review')
            destination = site / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(archive.read(item))
# Resolve shared libraries for the trusted local interpreter and exact wheel binaries.
pending = [target, *rootfs.rglob('*.so'), *rootfs.rglob('*.so.*')]
copied = set()
while pending:
    executable = pending.pop()
    # Vendor libraries may rely on their parent extension's RPATH. Resolve
    # their dependencies using only copied vendor directories plus system libs.
    result = subprocess.run(['ldd', str(executable)], capture_output=True, text=True, check=False,
                            env={'PATH': '/usr/bin:/bin', 'LD_LIBRARY_PATH': ':'.join(str(p) for p in site.glob('*.libs'))})
    if 'not found' in result.stdout:
        raise ValueError('unresolved_runtime_library: ' + str(executable))
    for filename in re.findall(r'(/[^\s()]+)', result.stdout):
        library = Path(filename)
        if not library.is_file() or filename in copied:
            continue
        copied.add(filename)
        if library.is_relative_to(rootfs):
            continue
        destination = rootfs / library.relative_to('/')
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(library, destination)
        pending.append(destination)
manifest = {'python': sys.version, 'source': 'local WSL system interpreter; no user site packages',
            'wheels': {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in wheels},
            'rootfs': {str(p.relative_to(rootfs)): hashlib.sha256(p.read_bytes()).hexdigest()
                       for p in sorted(rootfs.rglob('*')) if p.is_file()}}
(context / 'rootfs-manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
(context / 'Dockerfile').write_text('''FROM scratch
COPY rootfs /
WORKDIR /work
COPY requirements-ml.lock requirements-ml-test.lock ./
COPY app ./app
COPY tests ./tests
COPY probe.py ./probe.py
ENV PYTHONHOME=/usr PYTHONPATH=/opt/site PYTHONUTF8=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 PYTHONHASHSEED=42 PYTHONDONTWRITEBYTECODE=1
USER 65534:65534
CMD ["/usr/bin/python3.12", "probe.py"]
''', encoding='utf-8')
print('Offline rootfs assembled and hashed; not yet sandbox-qualified.')
