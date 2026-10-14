"""Build + isolated acceptance before updating only the execution services."""
import select
import sys
from importlib.machinery import SourceFileLoader

sys.stdout.reconfigure(encoding="utf-8")
helper = SourceFileLoader("production_tools", "scripts/production-tools.py").load_module()
release = "/opt/agent-workbench/releases/20261013-word1"
compose = "docker compose --env-file /opt/agent-workbench/shared/.env.production -f compose.backend.yaml -f compose.office.yaml"
with helper.connect() as client:
    with client.open_sftp() as sftp:
        sftp.put("data/office-release.tgz", "/opt/agent-workbench/shared/word-release.tgz")
    command = (
        f"mkdir -p {release} && tar -xzf /opt/agent-workbench/shared/word-release.tgz -C {release} && cd {release} "
        f"&& {compose} build execution-api worker "
        f"&& docker run --rm --network none -v {release}/scripts/verify-word-runtime.py:/app/verify-word-runtime.py:ro "
        "--entrypoint python agent-workbench-execution-api /app/verify-word-runtime.py "
        f"&& {compose} up -d --no-deps --scale worker=2 execution-api worker"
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
        raise SystemExit("Word build/isolated acceptance failed; production execution services were not updated.")
    print("\nWord execution release deployed; Console/credentials preserved.")
