"""One explicitly authorized self-only calendar/email test; persist idempotency."""
import argparse
import hashlib
import json
import re
import sys
import uuid
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import requests

parser = argparse.ArgumentParser()
parser.add_argument("--confirm-self-test", action="store_true")
args = parser.parse_args()
if not args.confirm_self_test:
    raise SystemExit("Explicit self-only calendar/email test authorization required")
sys.stdout.reconfigure(encoding="utf-8")
root = Path("data/calendar-email-live-acceptance")
root.mkdir(parents=True, exist_ok=True)
base = "https://agent.purelamp.uk/api/v1"
private = Path("production-login.local.txt").read_text(encoding="utf-8-sig")
password = re.search(r"(?m)^密码\s*[：:]\s*(.+)$", private).group(1).strip()
session = requests.Session()
session.headers["Origin"] = "https://agent.purelamp.uk"


def call(method, path, **kwargs):
    response = session.request(method, base + path, timeout=60, **kwargs)
    if not response.ok:
        raise RuntimeError(f"Calendar self-test {path}: HTTP {response.status_code}")
    return response.json()


call("POST", "/auth/login", json={"email": "owner@agent.purelamp.uk", "password": password})
me = call("GET", "/users/me")
org = me["organizations"][0]["id"]
session.headers["x-organization-id"] = org
status = call("GET", "/calendar/status")
print(json.dumps({"configured": status["configured"], "connected": status["connected"]}), flush=True)
if not status["connected"]:
    raise SystemExit("Self calendar OAuth is not connected for this operator/organization")
request_file = root / "request.json"
if request_file.exists():
    stored = json.loads(request_file.read_text(encoding="utf-8"))
    if stored["org"] != org or stored["user"] != me["id"]:
        raise SystemExit("Existing synthetic test belongs to another context; no event created")
    payload = stored["payload"]
else:
    now = datetime.now(UTC)
    window = call("GET", "/calendar/freebusy", params={"start": (now + timedelta(minutes=8)).isoformat(), "end": (now + timedelta(minutes=55)).isoformat()})
    busy = window.get("calendars", {}).get("primary", {})
    if busy.get("errors"):
        raise SystemExit("Cannot verify own calendar availability")
    periods = [(datetime.fromisoformat(item["start"].replace("Z", "+00:00")), datetime.fromisoformat(item["end"].replace("Z", "+00:00"))) for item in busy.get("busy", [])]
    start = next((now + timedelta(minutes=minute) for minute in range(8, 46) if all(now + timedelta(minutes=minute + 10) <= a or now + timedelta(minutes=minute) >= b for a, b in periods)), None)
    if start is None:
        raise SystemExit("No suitable self-test slot in the next 55 minutes; no event created")
    payload = {"requestId": str(uuid.uuid4()), "title": "Agent Workbench 会前提醒验收-" + uuid.uuid4().hex[:8],
               "start": start.isoformat(), "end": (start + timedelta(minutes=10)).isoformat(), "timezone": "Asia/Shanghai", "attendees": [],
               "description": "本人授权的合成测试；验证一次会前邮件，无参加人，不涉及真实业务。", "emailReminderMinutes": 5, "confirmed": True}
    request_file.write_text(json.dumps({"org": org, "user": me["id"], "payload": payload}, ensure_ascii=False, indent=2), encoding="utf-8")
identifier = hashlib.sha256(f"{org}:{me['id']}:{payload['requestId']}".encode()).hexdigest()
receipt_file = root / "receipt.json"
if receipt_file.exists() or datetime.fromisoformat(payload["start"]) <= datetime.now(UTC):
    receipt = call("POST", "/calendar/reconcile", json={"id": identifier})
else:
    receipt = call("POST", "/calendar/events", json=payload)
    receipt_file.write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")
assert receipt["status"] == "succeeded", receipt["status"]
assert receipt["reminder"]["verified"] and receipt["reminder"]["minutes"] == 5
again = call("POST", "/calendar/reconcile", json={"id": identifier})
assert again["id"] == receipt["id"] and again["reminder"]["verified"]
receipt_file.write_text(json.dumps(again, ensure_ascii=False, indent=2), encoding="utf-8")
expected = datetime.fromisoformat(again["reminder"]["scheduled_at"].replace("Z", "+00:00")).astimezone(timezone(timedelta(hours=8)))
summary = {"event_id": identifier, "title": payload["title"], "reminder_expected_Asia_Shanghai": expected.isoformat(),
           "reminder_config": "google_receipt_verified", "attendees": 0, "actual_email_received": "awaiting_confirmation"}
(root / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(summary, ensure_ascii=False), flush=True)
