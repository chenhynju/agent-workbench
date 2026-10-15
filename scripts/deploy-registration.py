"""Stage only registration changes over the verified production source snapshot."""

import argparse
import hashlib
import json
import runpy
import select
import tarfile
from pathlib import Path

BASE = "/opt/agent-workbench/releases/20261014-office1"
RELEASE = "/opt/agent-workbench/releases/20261014-register1"
IMAGE = "agent-workbench-console-api:20261014-register1"
FILES = [
    "console/apps/api/src/modules/auth/auth.service.ts",
    "console/apps/api/src/modules/auth/dto/register.dto.ts",
    "console/apps/api/src/modules/auth/dto/login.dto.ts",
    "console/apps/api/src/modules/mail/mail.service.ts",
    "console/apps/api/src/modules/organizations/organizations.controller.ts",
    "console/apps/api/scripts/test-registration.ts",
    "console/apps/web/src/app/register/page.tsx",
    "console/apps/web/src/app/check-email/page.tsx",
    "console/apps/web/src/app/login/page.tsx",
]
parser = argparse.ArgumentParser()
parser.add_argument("action", choices=["prepare", "publish"])
args = parser.parse_args()
root = Path(__file__).resolve().parents[1]
connect = runpy.run_path(str(root / "scripts/production-tools.py"))["connect"]
archive = root / "data/registration-overlay.tgz"


def execute(client, command, timeout=1800):
    _, out, _ = client.exec_command(command, timeout=timeout)
    channel = out.channel
    while not channel.exit_status_ready() or channel.recv_ready() or channel.recv_stderr_ready():
        if channel.recv_ready():
            print(channel.recv(65536).decode("utf-8", errors="replace"), end="", flush=True)
        if channel.recv_stderr_ready():
            print(channel.recv_stderr(65536).decode("utf-8", errors="replace"), end="", flush=True)
        select.select([channel], [], [], 1)
    if channel.recv_exit_status():
        raise RuntimeError("Registration operation failed; completed phases retained")


compose = "docker compose --env-file /opt/agent-workbench/shared/.env.production -f compose.backend.yaml -f compose.office.yaml -f compose.registration.yaml"
with connect() as client:
    if args.action == "prepare":
        with tarfile.open(archive, "w:gz") as tar:
            for name in FILES:
                tar.add(root / name, arcname=name)
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        with client.open_sftp() as sftp:
            sftp.put(str(archive), "/opt/agent-workbench/shared/registration-overlay.tgz")
        execute(
            client,
            f"""test -d {BASE} && if [ ! -e {RELEASE} ]; then cp -a {BASE} {RELEASE}; else test "$(docker inspect agent-workbench-console-api-1 --format '{{{{index .Config.Labels "com.docker.compose.project.working_dir"}}}}')" != '{RELEASE}'; fi && tar -xzf /opt/agent-workbench/shared/registration-overlay.tgz -C {RELEASE}""",
            timeout=90,
        )
        with client.open_sftp() as sftp:
            with sftp.open(RELEASE + "/compose.registration.yaml", "w") as stream:
                stream.write("services:\n  console-api:\n    image: " + IMAGE + "\n")
            package_path = RELEASE + "/console/apps/api/package.json"
            with sftp.open(package_path) as stream:
                package = json.loads(stream.read())
            package["scripts"]["test:registration"] = "ts-node --files scripts/test-registration.ts"
            with sftp.open(package_path, "w") as stream:
                stream.write(json.dumps(package, indent=2))
        execute(
            client,
            f'cd {RELEASE} && {compose} build console-api && docker run --rm --network none -e NODE_ENV=production --entrypoint /workspace/apps/api/node_modules/.bin/ts-node {IMAGE} --files scripts/test-registration.ts && printf "%s" "{digest}" > .registration-acceptance-passed',
        )
        # Frontend baseline is the staged production snapshot, not unrelated dirty ML code.
        execute(
            client,
            f"tar --exclude=node_modules --exclude=.next --exclude='.env*' --exclude=.vercel -czf /opt/agent-workbench/shared/registration-console-source.tgz -C {RELEASE} console",
            timeout=90,
        )
        with client.open_sftp() as sftp:
            sftp.get(
                "/opt/agent-workbench/shared/registration-console-source.tgz",
                str(root / "data/registration-console-source.tgz"),
            )
        staging = root / "data/registration-staging"
        staging.mkdir(exist_ok=True)
        with tarfile.open(root / "data/registration-console-source.tgz") as tar:
            for member in tar.getmembers():
                if not (staging / member.name).resolve().is_relative_to(staging.resolve()):
                    raise RuntimeError("Invalid source archive path")
            tar.extractall(staging, filter="data")
        link = staging / "console/apps/web/.vercel"
        link.mkdir(exist_ok=True)
        (link / "project.json").write_bytes((root / "console/apps/web/.vercel/project.json").read_bytes())
        print("\nRegistration image and unit checks passed; staged frontend source ready")
    else:
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        cfg = json.loads((root / "registration-mail.local.json").read_text())
        allowed = {"RESEND_API_KEY", "EMAIL_FROM", "EMAIL_PROVIDER", "REQUIRE_EMAIL_VERIFICATION"}
        if set(cfg) - allowed or not cfg.get("RESEND_API_KEY") or cfg.get("EMAIL_PROVIDER") != "resend":
            raise RuntimeError("Invalid private mail configuration")
        # A read-only sender/auth validation must succeed before enabling signup.
        if not (root / "data/registration-mail-validated.json").exists():
            raise RuntimeError("Mail configuration has not passed validation")
        validation = json.loads((root / "data/registration-mail-validated.json").read_text())
        if (
            validation.get("config_sha256")
            != hashlib.sha256((root / "registration-mail.local.json").read_bytes()).hexdigest()
        ):
            raise RuntimeError("Mail configuration changed after validation")
        execute(
            client,
            f'cd {RELEASE} && test "$(cat .registration-acceptance-passed)" = "{digest}" && python3 scripts/backup-database.py --verify',
            timeout=180,
        )
        with client.open_sftp() as sftp:
            with sftp.open("/opt/agent-workbench/shared/.env.production") as stream:
                env_text = stream.read().decode()
            import re

            for key, value in cfg.items():
                if "\n" in value or "\r" in value:
                    raise RuntimeError("Invalid environment value")
                pattern = r"(?m)^" + re.escape(key) + r"=.*$"
                encoded = json.dumps(value, ensure_ascii=False)
                env_text = (
                    re.sub(pattern, lambda _: key + "=" + encoded, env_text)
                    if re.search(pattern, env_text)
                    else env_text + "\n" + key + "=" + encoded + "\n"
                )
            with sftp.open("/opt/agent-workbench/shared/.env.production", "w") as stream:
                stream.write(env_text)
            sftp.chmod("/opt/agent-workbench/shared/.env.production", 0o600)
        execute(
            client,
            f"cd {RELEASE} && {compose} up -d --no-deps console-api && {compose} ps console-api && curl -fsS --retry 10 --retry-delay 2 --retry-connrefused https://api-agent.purelamp.uk/api/v1/health/ready",
            timeout=120,
        )
        print("\nRegistration Console API published; execution API and Workers unchanged")
