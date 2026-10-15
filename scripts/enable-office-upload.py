"""Expand only the authenticated ticket upload route, preserve other Caddy sites."""

import re
import subprocess
from pathlib import Path

path = Path("/etc/caddy/Caddyfile")
original = path.read_text()
if "api-agent.purelamp.uk" not in original:
    candidates = [
        candidate
        for candidate in Path("/etc/caddy/sites-enabled").glob("*.caddy")
        if "api-agent.purelamp.uk" in candidate.read_text()
    ]
    if len(candidates) != 1:
        raise SystemExit("Could not uniquely locate API site; no change made")
    path = candidates[0]
    original = path.read_text()
match = re.search(r"(?m)^\s*(?:https://)?api-agent\.purelamp\.uk(?::443)?\s*\{", original)
if not match:
    raise SystemExit("API site format not recognized; no change made")
level = 0
end = None
for index in range(original.index("{", match.start()), len(original)):
    if original[index] == "{":
        level += 1
    if original[index] == "}":
        level -= 1
        if level == 0:
            end = index + 1
            break
section = original[match.start() : end]
if "@officeUpload" not in section:
    marker = re.search(r"(?m)^\s*@api\s+path\s+/api/v1/\*", section)
    if not marker:
        raise SystemExit("API matcher format not recognized; no change made")
    addition = "\n    @officeUpload path /api/v1/workbench/direct-upload\n    handle @officeUpload {\n        request_body {\n            max_size 12MB\n        }\n        reverse_proxy 127.0.0.1:3161\n    }\n"
    updated = section[: marker.start()] + addition + section[marker.start() :]
    candidate = path.with_name("Caddyfile.office-candidate")
    candidate.write_text(original[: match.start()] + updated + original[end:])
    subprocess.run(["caddy", "validate", "--config", str(candidate), "--adapter", "caddyfile"], check=True)
    backup = path.with_name("Caddyfile.before-office")
    if not backup.exists():
        backup.write_text(original)
    path.write_text(candidate.read_text())
    try:
        subprocess.run(["systemctl", "reload", "caddy"], check=True)
    except Exception:
        path.write_text(original)
        raise
print("Dedicated signed-upload route accepts 12MB; all other API routes retain existing limits")
