"""End-to-end natural-language Word acceptance using synthetic material only."""

import hashlib
import json
import re
import sys
import time
import uuid
from pathlib import Path

import requests
from docx import Document
from PIL import Image
from pypdf import PdfReader

sys.stdout.reconfigure(encoding="utf-8")
folder = Path("data/word-live-acceptance")
folder.mkdir(exist_ok=True)
image = folder / "source.png"
Image.new("RGB", (100, 40), "blue").save(image)
source = folder / "source.docx"
document = Document()
document.add_paragraph("1. 项目概述")
document.add_paragraph("这是合成验收文件。原始正文必须完整保留，项目目标是制作可编辑办公成果。")
document.add_picture(str(image))
document.add_page_break()
document.add_paragraph("2. 交付范围")
document.add_paragraph("交付包括Word编辑、目录、页码及处理记录。此处不包含任何真实客户资料。")
document.add_table(rows=1, cols=1).cell(0, 0).text = "合成表格必须保留"
document.save(source)
original_hash = hashlib.sha256(source.read_bytes()).hexdigest()
password = (
    re.search(r"(?m)^密码\s*[：:]\s*(.+)$", Path("production-login.local.txt").read_text(encoding="utf-8"))
    .group(1)
    .strip()
)
session = requests.Session()
session.headers["Origin"] = "https://agent.purelamp.uk"
base = "https://agent.purelamp.uk/api/v1"


def call(method, path, **kwargs):
    result = session.request(method, base + path, timeout=90, **kwargs)
    result.raise_for_status()
    return result


call("POST", "/auth/login", json={"email": "owner@agent.purelamp.uk", "password": password})
profile = call("GET", "/users/me").json()
session.headers["x-organization-id"] = profile["organizations"][0]["id"]
asset = call(
    "POST", "/workbench/assets", files={"file": ("word-acceptance.docx", source.read_bytes())}
).json()
identifier = call(
    "POST",
    "/workbench/tasks",
    headers={"Idempotency-Key": str(uuid.uuid4())},
    json={
        "kind": "office",
        "assets": [asset["id"]],
        "outputs": ["docx"],
        "goal": "编辑上传的Word，保留全部正文、表格和图片，不要追加替代报告。把1. 项目概述和2. 交付范围设置为一级标题。正文统一为Noto Sans CJK SC字体11磅，标题同字体16磅。独立图片居中；页眉为合成验收报告；添加连续页码但不重启编号，添加三级自动目录，并在独立摘要区添加基于原文的摘要。",
        "context": "这是合成验收任务，没有外部操作。只有一个目标文件。",
        "timezone": "Asia/Shanghai",
    },
).json()["id"]
print(json.dumps({"task": identifier}), flush=True)
folder = folder / identifier
folder.mkdir(exist_ok=True)
for _ in range(100):
    detail = call("GET", "/workbench/tasks/" + identifier).json()
    if detail["status"] in {"completed", "failed", "waiting_input", "cancelled"}:
        break
    time.sleep(3)
(folder / "acceptance.json").write_text(json.dumps(detail, ensure_ascii=False, indent=2), encoding="utf-8")
assert detail["status"] == "completed", (detail["status"], detail.get("error"), detail.get("result"))
for artifact in detail["artifacts"]:
    data = call("GET", "/workbench/artifacts/" + artifact["id"]).content
    assert hashlib.sha256(data).hexdigest() == artifact["sha256"]
    (folder / artifact["name"]).write_bytes(data)
log = json.loads((folder / "word-edit-log.json").read_text(encoding="utf-8"))
assert log["source_sha256"] == original_hash
assert log["fields"] == "updated_by_libreoffice", log
result = Document(folder / "document.docx")
assert len(result.inline_shapes) == 1
assert result.tables[0].cell(0, 0).text == "合成表格必须保留"
assert "原始正文必须完整保留" in "\n".join(p.text for p in result.paragraphs)
assert (folder / "document.pdf").exists()
assert all("合成验收报告" in page.extract_text() for page in PdfReader(folder / "document.pdf").pages)
print(
    json.dumps(
        {
            "task": identifier,
            "status": "passed",
            "fields": log["fields"],
            "files": [item["name"] for item in detail["artifacts"]],
            "usage": detail["usage"],
        },
        ensure_ascii=False,
    ),
    flush=True,
)
