"""Actual sandbox checks plus real fits. No credentials or business inputs."""

import base64
import io
import json
import os
import socket
import subprocess
import sys
import tarfile
from pathlib import Path


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


require(os.getuid() == 65534, 'nonroot_required')
require(not any(key for key in os.environ if any(token in key.upper() for token in ('SECRET', 'TOKEN', 'API_KEY', 'PASSWORD'))),
        'credential_environment_present')
status = Path('/proc/self/status').read_text()
require('CapEff:\t0000000000000000' in status, 'capabilities_present')
require('NoNewPrivs:\t1' in status, 'no_new_privileges_required')
require('Seccomp:\t2' in status, 'seccomp_filter_required')
require(set(os.listdir('/sys/class/net')) == {'lo'}, 'external_network_interface_present')
try:
    with socket.create_connection(('1.1.1.1', 443), timeout=1):
        raise RuntimeError('external_network_accessible')
except OSError:
    pass
try:
    Path('/work/forbidden-write').write_text('unexpected')
    raise RuntimeError('root_filesystem_writable')
except OSError:
    pass
cgroup = Path('/sys/fs/cgroup')
memory = (cgroup / 'memory.max').read_text().strip()
quota, period = (cgroup / 'cpu.max').read_text().split()
pids = (cgroup / 'pids.max').read_text().strip()
require(memory != 'max' and int(memory) <= 1024**3, 'memory_limit_missing')
require(quota != 'max' and int(quota) <= int(period), 'cpu_limit_missing')
require(pids != 'max' and int(pids) <= 64, 'pids_limit_missing')
output = Path('/output')
capacity = os.statvfs(output)
require(capacity.f_blocks * capacity.f_frsize <= 64 * 1024**2, 'output_disk_limit_missing')
print(json.dumps({'sandbox_checks': 'PASS', 'memory_max': memory, 'cpu_max': [quota, period],
                  'pids_max': pids, 'output_bytes_max': capacity.f_blocks * capacity.f_frsize}), flush=True)
subprocess.run([sys.executable, '-m', 'pytest', 'tests/test_ml_core.py', '-q', '--tb=short',
                '-p', 'no:cacheprovider', '--basetemp', '/tmp/pytest'], check=True, timeout=180)
subprocess.run([sys.executable, '-m', 'app.workbench.ml.acceptance', str(output / 'evidence')], check=True, timeout=180)
print((output / 'evidence/results.json').read_text(), flush=True)
archive = io.BytesIO()
with tarfile.open(fileobj=archive, mode='w:gz') as stream:
    stream.add(output / 'evidence', arcname='evidence')
print('EVIDENCE_TAR_BASE64:' + base64.b64encode(archive.getvalue()).decode('ascii'), flush=True)
print('SANDBOX_REAL_COMPUTE_PASS', flush=True)
