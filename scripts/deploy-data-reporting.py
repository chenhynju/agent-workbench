"""Excel R2 staged build/isolated checks, then backed-up additive production rollout."""
import argparse
import hashlib
import select
import sys
from importlib.machinery import SourceFileLoader
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
parser = argparse.ArgumentParser()
parser.add_argument("action", choices=["prepare", "publish"])
parser.add_argument("--release", choices=["20261013-data1", "20261013-office2", "20261014-office1"], default="20261013-data1")
args = parser.parse_args()
helper = SourceFileLoader("production_tools", "scripts/production-tools.py").load_module()
release = "/opt/agent-workbench/releases/" + args.release
archive = "/opt/agent-workbench/shared/" + args.release + ".tgz"
digest = hashlib.sha256(Path("data/office-release.tgz").read_bytes()).hexdigest()
compose = "docker compose --env-file /opt/agent-workbench/shared/.env.production -f compose.backend.yaml -f compose.office.yaml"
with helper.connect() as client:
    if args.action == "prepare":
        with client.open_sftp() as sftp:
            sftp.put("data/office-release.tgz", archive)
        command = (
            f"mkdir -p {release} && tar -xzf {archive} -C {release} && cd {release} "
            f"&& {compose} build execution-migrate execution-api worker console-api "
            "&& python3 scripts/verify-postgres-office.py "
            f"&& docker run --rm --network none -v {release}/scripts/verify-word-runtime.py:/app/verify-word-runtime.py:ro "
            "--entrypoint python agent-workbench-execution-api /app/verify-word-runtime.py "
            f"&& docker run --rm --network none -v {release}/scripts/verify-ppt-runtime.py:/app/verify-ppt-runtime.py:ro "
            "--entrypoint python agent-workbench-execution-api /app/verify-ppt-runtime.py "
            f"&& printf '%s' '{digest}' > .data-isolated-acceptance-passed"
        )
    else:
        command = (
            f"cd {release} && test \"$(cat .data-isolated-acceptance-passed)\" = '{digest}' "
            "&& python3 scripts/backup-database.py --verify "
            f"&& {compose} stop worker "
            f"&& {compose} run --rm --no-deps -T execution-migrate "
            f"&& {compose} up -d --no-deps --scale worker=2 execution-api worker console-api "
            f"&& {compose} ps"
        )
    _, stdout, _ = client.exec_command(command, timeout=1800)
    channel = stdout.channel
    while not channel.exit_status_ready() or channel.recv_ready() or channel.recv_stderr_ready():
        if channel.recv_ready():
            print(channel.recv(65536).decode(errors="replace"), end="", flush=True)
        if channel.recv_stderr_ready():
            print(channel.recv_stderr(65536).decode(errors="replace"), end="", flush=True)
        select.select([channel], [], [], 1)
    if channel.recv_exit_status():
        raise SystemExit(f"Excel R2 {args.action} failed. Inspect the completed phase before retrying.")
    print(f"\nExcel R2 {args.action} completed; credentials and Console bootstrap preserved.")
