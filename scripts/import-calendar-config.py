"""Move operator-supplied credentials from a document into private configuration."""
import json
import re
from pathlib import Path

document = Path("docs/GOOGLE_CALENDAR_SETUP.zh-CN.md")
text = document.read_text(encoding="utf-8-sig")
clients = re.findall(r"(?m)^CALENDAR_GOOGLE_CLIENT_ID\s*=\s*([\w-]+\.apps\.googleusercontent\.com)\s*$", text)
secrets = re.findall(r"(?m)^CALENDAR_GOOGLE_CLIENT_SECRET\s*=\s*(GOCSPX-[\w-]+)\s*$", text)
if not clients or not secrets:
    raise SystemExit("No valid production OAuth credentials found; document unchanged")
private = Path("calendar-config.local.json")
private.write_text(json.dumps({"CALENDAR_GOOGLE_CLIENT_ID": clients[0],
                              "CALENDAR_GOOGLE_CLIENT_SECRET": secrets[0],
                              "CALENDAR_GOOGLE_REDIRECT_URI": "https://agent.purelamp.uk/api/v1/calendar/google/callback"}), encoding="utf-8")
sanitized = re.sub(r"[\w-]+\.apps\.googleusercontent\.com", "[客户端 ID 已移入私有配置]", text)
sanitized = re.sub(r"GOCSPX-[\w-]+", "[客户端 Secret 已移入私有配置]", sanitized)
document.write_text(sanitized, encoding="utf-8")
print("Production OAuth credentials saved privately; document values redacted; other user additions preserved")
