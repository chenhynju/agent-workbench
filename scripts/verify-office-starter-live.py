"""Two synthetic natural-language template fills, with signed downloads and field checks."""

import argparse
import hashlib
import json
import re
import time
import uuid
from pathlib import Path

import httpx
from docx import Document
from pptx import Presentation

root = Path("data/office-starter-live")
root.mkdir(exist_ok=True)
parser = argparse.ArgumentParser()
parser.add_argument("--case", choices=["weekly", "minutes"])
args = parser.parse_args()
session = httpx.Client(timeout=60, headers={"Origin": "https://agent.purelamp.uk"})
base = "https://agent.purelamp.uk/api/v1"


def call(method, path, **kwargs):
    response = session.request(method, base + path, **kwargs)
    if not response.is_success:
        raise RuntimeError(f"{path}: HTTP {response.status_code}")
    return response.json()


password = (
    re.search(
        r"(?m)^密码\s*[：:]\s*(.+)$", Path("production-login.local.txt").read_text(encoding="utf-8-sig")
    )
    .group(1)
    .strip()
)
call("POST", "/auth/login", json={"email": "owner@agent.purelamp.uk", "password": password})
session.headers["x-organization-id"] = call("GET", "/users/me")["organizations"][0]["id"]
cases = [
    (
        "weekly",
        "pptx",
        {
            "项目名称": "合成周报试点",
            "报告周期": "2026-10-14至20日",
            "负责人": "张三",
            "本周结论": "文件上传功能完成，容量验收待完成",
            "本周成果": "上传接口与登录接口完成",
            "验证依据": "18项合成测试中17项通过，1项待定位",
            "当前风险": "大文件可能增加内存占用",
            "需要支持": "运维提供容量监测",
            "下周计划": "完善文件限额并复核失败用例",
            "交付日期": "待确认",
        },
    ),
    (
        "minutes",
        "docx",
        {
            "项目名称": "合成评审会议",
            "报告周期": "2026-10-14 10:00",
            "负责人": "张三",
            "参会人员": "张三和李四",
            "会议目的": "确认文件试点范围",
            "讨论摘要": "讨论容量限额和错误提示",
            "已确认决定": "先修复错误提示，再评估扩容",
            "行动事项": "张三完善提示；李四核对容量",
            "责任人与期限": "张三10月20日完成；李四期限待确认",
            "未决问题": "扩容预算和完成日期未定",
        },
    ),
]
for name, extension, values in cases:
    if args.case and args.case != name:
        continue
    source = Path("templates/office-starter/v1") / (name + "." + extension)
    content = source.read_bytes()
    ticket = call(
        "POST",
        "/workbench/upload-ticket",
        json={
            "name": "starter-" + source.name,
            "size": len(content),
            "digest": hashlib.sha256(content).hexdigest(),
        },
    )
    response = httpx.post(
        ticket["url"],
        headers={"x-upload-ticket": ticket["ticket"]},
        files={"file": (source.name, content)},
        timeout=60,
    )
    assert response.status_code == 201
    instructions = "编辑上传的唯一模板，只用明确replace_text替换所有实际存在的【字段】占位符，使用材料对应值，不留未替换字段；不编造、不另写新文稿，不增加摘要或目录。保持页脚、页码和原对象与章节。"
    if extension == "pptx":
        instructions += "保留4页，不追加页面。微软雅黑标题32磅正文20磅，ppt.page_numbers=false，footer_text为空，不增加新页脚页码。每字段不超过50字。"
    created = call(
        "POST",
        "/workbench/tasks",
        json={
            "kind": "office",
            "goal": instructions,
            "context": json.dumps(values, ensure_ascii=False),
            "assets": [response.json()["id"]],
            "outputs": [extension],
        },
        headers={"Idempotency-Key": str(uuid.uuid4())},
    )
    print(json.dumps({"created": created["id"], "case": source.name}), flush=True)
    folder = root / created["id"]
    folder.mkdir(exist_ok=True)
    for _ in range(100):
        detail = call("GET", "/workbench/tasks/" + created["id"])
        if detail["status"] not in {"queued", "running", "resume"}:
            break
        time.sleep(3)
    (folder / "acceptance.json").write_text(
        json.dumps(detail, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    assert detail["status"] == "completed", (detail["status"], detail.get("error"))
    for artifact in detail["artifacts"]:
        if artifact["name"].endswith("." + extension) or artifact["name"].endswith("-edit-log.json"):
            receipt = call("POST", "/workbench/download-ticket", json={"artifactId": artifact["id"]})
            download = httpx.get(receipt["url"], timeout=60)
            assert download.is_success
            assert hashlib.sha256(download.content).hexdigest() == artifact["sha256"]
            (folder / artifact["name"]).write_bytes(download.content)
    if extension == "pptx":
        deck = Presentation(folder / "presentation.pptx")
        assert len(deck.slides) == 4
        text = "\n".join(
            shape.text for slide in deck.slides for shape in slide.shapes if shape.has_text_frame
        )
    else:
        document = Document(folder / "document.docx")
        text = "\n".join(p.text for p in document.paragraphs)
    assert "【" not in text, "Unreplaced template fields"
    assert all(value in text for value in values.values()), "Template changed a required synthetic value"
    assert hashlib.sha256(source.read_bytes()).digest() == hashlib.sha256(content).digest()
    print(
        json.dumps({"completed": created["id"], "fields_verified": len(values), "case": source.name}),
        flush=True,
    )
