"""Actual dedicated containers and independent controller process; no mocked pool."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from app.store import connection
from app.workbench.data.datasets import DatasetInvalid
from app.workbench.ml.jobs import finish
from app.workbench.ml.runtime import LocalPool
from app.workbench.ml.worker import tick
from tests.test_ml_vertical import cleaned_fixture, request

pytest_plugins = ["tests.test_dataset_versions"]


def stop_controller_tree(child):
    """Terminate the owned venv launcher and its real interpreter descendants."""
    if child.poll() is not None:
        return
    if os.name == 'nt':
        subprocess.run(['taskkill', '/PID', str(child.pid), '/T', '/F'], check=True,
                       capture_output=True, timeout=20,
                       creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    else:
        child.kill()
    child.wait(timeout=15)


@pytest.mark.skipif(os.getenv("ML_REAL_RECOVERY") != "1", reason="requires qualified dedicated local CPU pool")
@pytest.mark.parametrize("mode", ["cancel", "controller_crash"])
def test_actual_controller_cancel_and_crash_recovery(dataset_client, mode):
    client, root = dataset_client
    _, plan = cleaned_fixture(root)
    pool = LocalPool.from_environment()
    saved = request(client, "POST", "/api/workbench/experiments/plans", {"plan": plan}, key="recovery-plan")
    request(client, "POST", f"/api/workbench/experiments/plans/{saved['id']}/confirm", {"expected_revision": 1, "plan_hash": saved['plan_hash']})
    job = request(client, "POST", "/api/workbench/experiments/jobs", {"plan_id": saved['id'], "plan_hash": saved['plan_hash']}, key="recovery-job")
    control_env = {k: v for k, v in os.environ.items() if k.upper() in {'PATH', 'SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP', 'PYTHONPATH'} or k.startswith(('AGENT_', 'WORKBENCH_', 'ML_LOCAL_'))}
    script = "from app.workbench.ml.worker import tick; from app.workbench.ml.runtime import LocalPool; tick(LocalPool.from_environment(), 'actual-recovery-controller')"
    log = root / 'controller.log'
    with log.open('wb') as stream:
        child = subprocess.Popen([sys.executable, '-c', script], env=control_env, stdout=stream, stderr=stream, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        try:
            deadline = time.monotonic() + 150
            container = None
            while time.monotonic() < deadline:
                with connection() as db:
                    state = dict(db.execute('SELECT * FROM wb_ml_jobs WHERE id=?', (job['id'],)).fetchone())
                if state['container_id']:
                    container = state['container_id']
                    break
                if child.poll() is not None:
                    pytest.fail('Controller exited before container registration: ' + log.read_text(errors='replace')[-2000:])
                time.sleep(.2)
            assert container, 'Bounded wait expired before actual container registration'
            old_fence = state['fencing']
            if mode == 'cancel':
                request(client, 'POST', f"/api/workbench/experiments/jobs/{job['id']}/cancel")
                assert child.wait(timeout=150) == 0
            else:
                stop_controller_tree(child)
                # Advance only this fixture's lease deadline, without waiting two minutes.
                with connection() as db:
                    db.execute('UPDATE wb_ml_jobs SET lease_until=? WHERE id=?', (time.time()-1, job['id']))
                assert tick(pool, 'actual-recovery-worker') is False
                with connection() as db:
                    with pytest.raises(DatasetInvalid, match='stale'):
                        finish(db, job['id'], 'actual-recovery-controller', old_fence, 1, {'fake_late_output': True}, runtime_reclaimed=True)
            assert container not in pool.docker('ps', '-aq', '--no-trunc').splitlines()
            with connection() as db:
                final = dict(db.execute('SELECT * FROM wb_ml_jobs WHERE id=?', (job['id'],)).fetchone())
                ledger = dict(db.execute('SELECT * FROM wb_ml_cpu_ledger WHERE job_id=?', (job['id'],)).fetchone())
            assert final['status'] == ('cancelled' if mode == 'cancel' else 'lease_lost')
            assert final['container_id'] is None and ledger['status'] == 'settled'
            assert final['result'] is None
            if mode == 'controller_crash':
                assert final['fencing'] > old_fence and ledger['charged_seconds'] == final['reserved_seconds']
                assert tick(pool, 'actual-no-refit-worker') is False
            Path(f'.test-runs/ml-real-{mode}.json').write_text(json.dumps({'job': job['id'], 'container': container, 'status': final['status'], 'fencing': final['fencing'], 'ledger': ledger, 'absence_verified': True}, indent=2), encoding='utf-8')
        finally:
            if child.poll() is None:
                stop_controller_tree(child)
