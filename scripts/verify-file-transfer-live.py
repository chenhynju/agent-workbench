"""Synthetic >4.5MB direct upload plus scope/replay and download acceptance."""

import hashlib
import json
import re
import sys
from pathlib import Path

import requests

sys.stdout.reconfigure(encoding="utf-8")
base = "https://agent.purelamp.uk/api/v1"
session = requests.Session()
session.headers["Origin"] = "https://agent.purelamp.uk"
password = (
    re.search(r"(?m)^密码\s*[：:]\s*(.+)$", Path("production-login.local.txt").read_text(encoding="utf-8"))
    .group(1)
    .strip()
)
response = session.post(
    base + "/auth/login", json={"email": "owner@agent.purelamp.uk", "password": password}, timeout=30
)
assert response.ok, response.status_code
profile = session.get(base + "/users/me", timeout=30).json()
session.headers["x-organization-id"] = profile["organizations"][0]["id"]
content = ("category,value\n" + ("synthetic_" + "a" * 65 + ",1\n") * 70000).encode()
assert 4_500_000 < len(content) < 10_000_000
response = session.post(
    base + "/workbench/upload-ticket",
    json={"name": "large-synthetic.csv", "size": len(content), "digest": hashlib.sha256(content).hexdigest()},
    timeout=30,
)
assert response.ok, response.status_code
ticket = response.json()
uploaded = requests.post(
    ticket["url"],
    headers={"Origin": "https://agent.purelamp.uk", "x-upload-ticket": ticket["ticket"]},
    files={"file": ("large-synthetic.csv", content)},
    timeout=90,
)
assert uploaded.status_code == 201, (uploaded.status_code, uploaded.text[:200])
assert uploaded.json()["profile"]["rows"] == 70000
replayed = requests.post(
    ticket["url"],
    headers={"Origin": "https://agent.purelamp.uk", "x-upload-ticket": ticket["ticket"]},
    files={"file": ("large-synthetic.csv", content)},
    timeout=90,
)
assert replayed.status_code != 201
tasks = session.get(base + "/workbench/tasks", timeout=30).json()
completed = next(item for item in tasks if item["status"] == "completed")
detail = session.get(base + "/workbench/tasks/" + completed["id"], timeout=30).json()
artifact = detail["artifacts"][0]
download = session.post(base + "/workbench/download-ticket", json={"artifactId": artifact["id"]}, timeout=30)
assert download.ok, download.status_code
url = download.json()["url"]
received = requests.get(url, headers={"Origin": "https://agent.purelamp.uk"}, timeout=45)
assert received.ok, received.status_code
assert hashlib.sha256(received.content).hexdigest() == artifact["sha256"]
assert requests.get(url, timeout=45).status_code != 200
print(
    json.dumps(
        {
            "upload_bytes": len(content),
            "rows": 70000,
            "large_upload": "passed",
            "upload_replay": "rejected",
            "download_hash": "matched",
            "download_replay": "rejected",
        }
    )
)
