"""Deploy the console-only fix, preserving worker containers and existing users."""

import base64
import sys
from importlib.machinery import SourceFileLoader
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
helper = SourceFileLoader("production_tools", "scripts/production-tools.py").load_module()
release = "/opt/agent-workbench/releases/20261013-playground1"
compose = "docker compose --env-file /opt/agent-workbench/shared/.env.production -f compose.backend.yaml -f compose.office.yaml"
inspect = """const {PrismaClient}=require('@prisma/client');const p=new PrismaClient();
Promise.all([p.aiModel.count(),p.aiProvider.count()]).then(v=>console.log(JSON.stringify({models:v[0],providers:v[1],configuredRuntimeKey:!!process.env.MODEL_KEY}))).finally(()=>p.$disconnect());"""
with helper.connect() as client:
    command = (
        "docker exec agent-workbench-console-api-1 node -e \"eval(Buffer.from('"
        + base64.b64encode(inspect.encode()).decode()
        + "','base64').toString())\""
    )
    _, out, err = client.exec_command(command, timeout=30)
    print(out.read().decode())
    print(err.read().decode())
    if out.channel.recv_exit_status():
        raise SystemExit("Catalog inspection failed")
    with client.open_sftp() as sftp:
        sftp.put(str(Path("data/office-release.tgz")), "/opt/agent-workbench/shared/playground-release.tgz")
    command = (
        f"mkdir -p {release} && tar -xzf /opt/agent-workbench/shared/playground-release.tgz -C {release} "
        f"&& cd {release} && {compose} build console-api console-migrate "
        f"&& {compose} run --rm --no-deps -T console-migrate pnpm exec ts-node scripts/sync-playground-model.ts "
        f"&& {compose} up -d --no-deps console-api"
    )
    _, out, err = client.exec_command(command, timeout=1200)
    # Read both streams concurrently to avoid deadlock on verbose Docker build output.
    channel = out.channel
    while not channel.exit_status_ready() or channel.recv_ready() or channel.recv_stderr_ready():
        import select

        if channel.recv_ready():
            print(channel.recv(65536).decode(errors="replace"), end="", flush=True)
        if channel.recv_stderr_ready():
            print(channel.recv_stderr(65536).decode(errors="replace"), end="", flush=True)
        select.select([channel], [], [], 1)
    code = channel.recv_exit_status()
    if code:
        raise SystemExit(code)
    print("\nConsole-only release deployed; workers and passwords preserved.")
