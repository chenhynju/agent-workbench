"""Read-only control retries do not repeat container mutations or fitting."""
import subprocess
from unittest.mock import patch

import pytest

from app.workbench.ml.runtime import LocalPool


@pytest.mark.parametrize('operation,repeated', [('ps', True), ('inspect', True), ('create', False), ('start', False), ('rm', False)])
def test_only_readonly_inventory_can_retry_timeout(operation, repeated):
    pool = LocalPool({'runtime_entrypoint_qualified': True, 'image': 'sha256:'+'a'*64,
                      'docker_socket': '/tmp/agent-ml-pool-12345678/docker.sock'})
    timeout = subprocess.TimeoutExpired('owned-test-command', 20)
    success = subprocess.CompletedProcess([], 0, stdout=b'[]', stderr=b'')
    with patch('app.workbench.ml.runtime.subprocess.run', side_effect=[timeout, success]) as run:
        if repeated:
            assert pool.docker(operation) == '[]'
            assert run.call_count == 2
        else:
            with pytest.raises(subprocess.TimeoutExpired):
                pool.docker(operation)
            assert run.call_count == 1
