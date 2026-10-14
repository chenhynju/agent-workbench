"""Authorized synthetic production Excel planning/confirmation/report acceptance."""
import hashlib
import json
import re
import sys
import time
import uuid
from pathlib import Path

import openpyxl
import requests

sys.stdout.reconfigure(encoding="utf-8")
root = Path("data/data-live-acceptance")
root.mkdir(parents=True, exist_ok=True)
base = "https://agent.purelamp.uk/api/v1"
private = Path("production-login.local.txt").read_text(encoding="utf-8-sig")
password = re.search(r"(?m)^密码\s*[：:]\s*(.+)$", private).group(1).strip()
session = requests.Session()
session.headers["Origin"] = "https://agent.purelamp.uk"


def call(method, path, **kwargs):
    response = session.request(method, base + path, timeout=60, **kwargs)
    if not response.ok:
        raise RuntimeError(f"{method} {path}: HTTP {response.status_code}; {response.text[:250]}")
    return response.json()


call("POST", "/auth/login", json={"email": "owner@agent.purelamp.uk", "password": password})
me = call("GET", "/users/me")
session.headers["x-organization-id"] = me["organizations"][0]["id"]
assets = []
for filename in ("input-one.csv", "input-two.csv"):
    source = Path("data/data-acceptance") / filename
    content = source.read_bytes()
    ticket = call("POST", "/workbench/upload-ticket", json={"name": filename, "size": len(content), "digest": hashlib.sha256(content).hexdigest()})
    uploaded = requests.post(ticket["url"], headers={"x-upload-ticket": ticket["ticket"]}, files={"file": (filename, content)}, timeout=60)
    assert uploaded.status_code == 201, f"Synthetic upload failed: HTTP {uploaded.status_code}"
    assets.append(uploaded.json()["id"])
goal = "两表字段相同，请按上传顺序追加。id保留文本和前导零，以id为订单唯一键，重复保留第一条；amount转换十进制金额，非法金额行隔离，不能补0；date按YYYY-MM-DD解析；按region汇总amount求和，金额2位小数，生成原生柱状图和快照Excel，单位元。保留原始明细、问题记录、来源及独立对账结果。输入仅合成测试数据，规则已完整，不提可选风格问题。"
key = str(uuid.uuid4())
payload = {"goal": goal, "kind": "analysis", "assets": assets, "outputs": ["xlsx"], "timezone": "Asia/Shanghai"}
created = call("POST", "/workbench/data-plans", json=payload, headers={"Idempotency-Key": key})
identifier = created["id"]
folder = root / identifier
folder.mkdir(exist_ok=True)
print(json.dumps({"created": identifier}), flush=True)
for _ in range(60):
    detail = call("GET", f"/workbench/tasks/{identifier}")
    if detail["status"] not in {"queued", "running", "resume"}:
        break
    time.sleep(3)
assert detail["status"] == "waiting_confirmation", (detail["status"], detail.get("error"))
assert detail["artifacts"] == [], "Unconfirmed plan published outputs"
draft = call("GET", f"/workbench/data-plans/{identifier}")
(folder / "planning.json").write_text(json.dumps(draft, ensure_ascii=False, indent=2), encoding="utf-8")
plan = draft["plan"]
assert not plan["questions"]
assert [s["index"] for s in plan["sources"]] == [0, 1]
assert plan["group_by"] == ["region"] and plan["chart"] == "bar"
assert len(plan["metrics"]) == 1 and plan["metrics"][0]["column"] == "amount" and plan["metrics"][0]["aggregation"] == "sum"
assert any(op["op"] == "dedupe" and op["keys"] == ["id"] and op["keep"] == "first" for op in plan["operations"])
assert any(op["op"] == "cast" and op["column"] == "amount" and op["dtype"] == "decimal" and op["on_error"] == "quarantine" for op in plan["operations"])
assert any(op["op"] == "date" and op["column"] == "date" and op["date_format"] == "%Y-%m-%d" for op in plan["operations"])
confirmation = {"revision": draft["revision"], "plan_hash": draft["plan_hash"]}
call("POST", f"/workbench/data-plans/{identifier}/confirm", json=confirmation)
call("POST", f"/workbench/data-plans/{identifier}/confirm", json=confirmation)
for _ in range(60):
    detail = call("GET", f"/workbench/tasks/{identifier}")
    if detail["status"] not in {"queued", "running", "resume"}:
        break
    time.sleep(3)
assert detail["status"] == "completed", (detail["status"], detail.get("error"))
assert detail["result"]["acceptance"] == "awaiting_compatibility"
assert len(detail["artifacts"]) == 4
for artifact in detail["artifacts"]:
    ticket = call("POST", "/workbench/download-ticket", json={"artifactId": artifact["id"]})
    downloaded = requests.get(ticket["url"], timeout=60)
    assert downloaded.ok
    content = downloaded.content
    assert hashlib.sha256(content).hexdigest() == artifact["sha256"]
    (folder / artifact["name"]).write_bytes(content)
data = json.loads((folder / "dataset.json").read_text(encoding="utf-8"))
assert [row["id"] for row in data["rows"]] == ["001", "002", "003", "004"]
metric = plan["metrics"][0]["label"]
assert {row["region"]: float(row[metric]) for row in detail["result"]["analysis"]["table"]} == {"A": 30.15, "B": 8.75}
book = openpyxl.load_workbook(folder / "report.xlsx", data_only=False)
assert len(book["图表"]._charts) == 1
assert book["汇总"]["B5"].value == "=SUM(B2:B3)"
book.close()
assert call("POST", "/workbench/data-plans", json=payload, headers={"Idempotency-Key": key})["id"] == identifier
(folder / "acceptance.json").write_text(json.dumps(detail, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps({"completed": identifier, "rows": len(data["rows"]), "A": 30.15, "B": 8.75, "total": 38.90, "files": [a["name"] for a in detail["artifacts"]], "usage": detail["usage"]}, ensure_ascii=False), flush=True)
