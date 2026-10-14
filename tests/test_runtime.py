import pytest

from app.runtime import exclusive_worker


def test_worker_lock_rejects_second_owner_and_releases(tmp_path):
    path = str(tmp_path / "runs.db")
    with exclusive_worker(path):
        with pytest.raises(RuntimeError, match="Another worker"):
            with exclusive_worker(path):
                pytest.fail("Second worker acquired the lock")
    with exclusive_worker(path):
        pass
