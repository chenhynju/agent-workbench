"""Operator-only deployment helper. Credentials are never printed or archived."""
import argparse
import base64
import json
import sys
from pathlib import Path

import paramiko

sys.stdout.reconfigure(encoding="utf-8")


def connect():
    lines = Path("server.local.txt").read_text(encoding="utf-8-sig").splitlines()
    login = next(line.strip() for line in lines if line.strip().startswith("root/"))
    client = paramiko.SSHClient()
    client.load_host_keys(str(Path.home() / ".ssh" / "known_hosts"))
    client.set_missing_host_key_policy(paramiko.RejectPolicy())
    client.connect("170.106.161.82", username="root", password=login.split("/", 1)[1],
                   look_for_keys=False, allow_agent=False, timeout=15)
    return client


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["status", "run", "upload", "configure-calendar"])
    parser.add_argument("--command")
    parser.add_argument("--local")
    parser.add_argument("--remote")
    args = parser.parse_args()
    with connect() as client:
        if args.action == "configure-calendar":
            private = json.loads(Path("calendar-config.local.json").read_text(encoding="utf-8"))
            remote_file = "/opt/agent-workbench/shared/calendar-incoming.json"
            with client.open_sftp() as sftp:
                with sftp.open(remote_file, "w") as stream:
                    stream.write(json.dumps(private))
                sftp.chmod(remote_file, 0o600)
            program = """import base64,json,re,secrets,os
from pathlib import Path
source=Path('/opt/agent-workbench/shared/calendar-incoming.json')
values=json.loads(source.read_text())
target=Path('/opt/agent-workbench/shared/.env.production')
text=target.read_text()
for key,value in values.items():
    line=key+'='+value
    pattern=r'(?m)^'+re.escape(key)+r'=.*$'
    text=re.sub(pattern,lambda m:line,text) if re.search(pattern,text) else text+'\\n'+line+'\\n'
if not re.search(r'(?m)^CALENDAR_ENCRYPTION_KEY=.+$',text):
    text+='\\nCALENDAR_ENCRYPTION_KEY='+base64.b64encode(secrets.token_bytes(32)).decode()+'\\n'
target.write_text(text)
os.chmod(target,0o600)
source.unlink()
print('Private calendar configuration updated; credentials not printed')
"""
            command = "python3 -c \"import base64;exec(base64.b64decode('" + base64.b64encode(program.encode()).decode() + "'))\""
            _, stdout, stderr = client.exec_command(command, timeout=30)
            print(stdout.read().decode())
            if stdout.channel.recv_exit_status():
                raise RuntimeError("Private configuration update failed")
            return
        if args.action == "upload":
            with client.open_sftp() as sftp:
                sftp.put(args.local, args.remote)
            print("Upload complete")
            return
        command = args.command if args.action == "run" else (
            "readlink -f /opt/agent-workbench/current; "
            "docker ps --format '{{.Names}} {{.Status}}'; df -h /; free -m; "
            "command -v libreoffice; command -v tesseract; "
            "ls -d /opt/agent-workbench/releases/*"
        )
        _, stdout, stderr = client.exec_command(command, timeout=240)
        print(stdout.read().decode("utf-8", errors="replace"))
        print(stderr.read().decode("utf-8", errors="replace"))
        code = stdout.channel.recv_exit_status()
        if code:
            raise SystemExit(code)


if __name__ == "__main__":
    main()
