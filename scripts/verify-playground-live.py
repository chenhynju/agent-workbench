"""Read-only catalog checks with both project accounts; does not print credentials."""

import json
import re
import sys
from pathlib import Path

import requests

sys.stdout.reconfigure(encoding="utf-8")
password = (
    re.search(r"(?m)^密码\s*[：:]\s*(.+)$", Path("production-login.local.txt").read_text(encoding="utf-8"))
    .group(1)
    .strip()
)
for email in ["owner@agent.purelamp.uk", "reviewer@agent.purelamp.uk"]:
    session = requests.Session()
    session.headers["Origin"] = "https://agent.purelamp.uk"
    response = session.post(
        "https://agent.purelamp.uk/api/v1/auth/login", json={"email": email, "password": password}, timeout=30
    )
    response.raise_for_status()
    profile = session.get("https://agent.purelamp.uk/api/v1/users/me", timeout=30)
    profile.raise_for_status()
    session.headers["x-organization-id"] = profile.json()["organizations"][0]["id"]
    models = session.get("https://agent.purelamp.uk/api/v1/models", timeout=30)
    models.raise_for_status()
    assert models.json(), "Catalog must have a usable model"
    assert all("envKey" not in model["provider"] for model in models.json())
    sessions = session.get("https://agent.purelamp.uk/api/v1/chat/sessions", timeout=30)
    expected = 200 if email.startswith("owner@") else 403
    assert sessions.status_code == expected, (email, sessions.status_code)
    print(
        json.dumps(
            {
                "account": email,
                "models": [model["slug"] for model in models.json()],
                "sessions_status": sessions.status_code,
                "permission_check": "passed",
            }
        )
    )
