"""Production PPT generation/edit/verified-chart checks with synthetic data only."""
import hashlib
import json
import re
import sys
import time
import uuid
from pathlib import Path

import httpx
from pptx import Presentation

sys.stdout.reconfigure(encoding="utf-8")
root = Path("data/ppt-live-acceptance")
root.mkdir(parents=True, exist_ok=True)
base = "https://agent.purelamp.uk/api/v1"
password = re.search(r"(?m)^密码\s*[：:]\s*(.+)$", Path("production-login.local.txt").read_text(encoding="utf-8-sig")).group(1).strip()
session = httpx.Client(timeout=60)
session.headers["Origin"] = "https://agent.purelamp.uk"


def call(method, path, **kwargs):
    response = session.request(method, base + path, timeout=60, **kwargs)
    if not response.is_success:
        raise RuntimeError(f"PPT acceptance {path}: HTTP {response.status_code}")
    return response.json()


call("POST", "/auth/login", json={"email": "owner@agent.purelamp.uk", "password": password})
me = call("GET", "/users/me")
session.headers["x-organization-id"] = me["organizations"][0]["id"]


def upload(name, content):
    ticket = call("POST", "/workbench/upload-ticket", json={"name": name, "size": len(content), "digest": hashlib.sha256(content).hexdigest()})
    response = httpx.post(ticket["url"], headers={"x-upload-ticket": ticket["ticket"]}, files={"file": (name, content)}, timeout=60)
    assert response.status_code == 201, response.status_code
    return response.json()["id"]


def task(label, goal, assets=None, context="", kind="office"):
    created = call("POST", "/workbench/tasks", json={"goal": goal, "context": context, "kind": kind, "assets": assets or [], "outputs": ["pptx"]}, headers={"Idempotency-Key": str(uuid.uuid4())})
    identifier = created["id"]
    print(json.dumps({"created": identifier, "case": label}), flush=True)
    for _ in range(100):
        detail = call("GET", f"/workbench/tasks/{identifier}")
        if detail["status"] not in {"queued", "running", "resume"}:
            break
        time.sleep(3)
    folder = root / identifier
    folder.mkdir(exist_ok=True)
    (folder / "acceptance.json").write_text(json.dumps(detail, ensure_ascii=False, indent=2), encoding="utf-8")
    assert detail["status"] == "completed", (detail["status"], detail.get("error"))
    assert any(artifact["name"] == "ppt-edit-log.json" for artifact in detail["artifacts"])
    for artifact in detail["artifacts"]:
        if artifact["name"] not in {"presentation.pptx", "presentation.pdf", "ppt-edit-log.json", "metrics.json"}:
            continue
        ticket = call("POST", "/workbench/download-ticket", json={"artifactId": artifact["id"]})
        result = httpx.get(ticket["url"], timeout=60)
        assert result.is_success
        assert hashlib.sha256(result.content).hexdigest() == artifact["sha256"]
        (folder / artifact["name"]).write_bytes(result.content)
    print(json.dumps({"completed": identifier, "case": label, "usage": detail["usage"]}), flush=True)
    return folder


plain = task("create_six_slides", "根据合成材料制作恰好6页PPT，emerald主题、微软雅黑、统一标题32磅正文20磅，包含封面、章节、双栏和总结，页脚为仅合成数据并有页码；原生可编辑文字，不增加未经提供的事实。", context="合成项目Alpha：已完成登录接口、文件上传、10项测试；下一步完善兼容性验收和操作手册。负责人张三，计划10月20日复核。没有真实客户信息，不要编造金额。")
original = Presentation(plain / "presentation.pptx")
assert len(original.slides) == 6
title = next(shape.text for shape in original.slides[0].shapes if shape.name == "WB:title")
asset = upload("synthetic-plain.pptx", (plain / "presentation.pptx").read_bytes())
edited = task("style_source_without_appending", f"编辑上传的唯一PPT，不追加任何新幻灯片，保留全部6页、正文、背景、对象和现有页脚页码。将标题统一微软雅黑30磅，正文18磅，表格12磅。仅把精确标题“{title}”替换为“合成复核报告”。只整理已有字体和文本，不添加新页脚或页码；ppt.page_numbers=false，footer_text为空。", [asset])
revised = Presentation(edited / "presentation.pptx")
assert len(revised.slides) == 6
assert [len(slide.shapes) for slide in revised.slides] == [len(slide.shapes) for slide in original.slides]
assert any(shape.text == "合成复核报告" for shape in revised.slides[0].shapes if shape.has_text_frame)
csv = upload("synthetic-ppt-sales.csv", b"region,revenue\nA,10\nA,20\nB,7\nB,3\n")
charted = task("program_values_native_chart", "按region分组对revenue求和，实际计算后制作恰好6页PPT，最后1页layout=chart是原生柱状图；前5页用合成数据说明方法、结果和边界，不能编造数字。不用图表图片代替原生柱状图，使用emerald主题。", [csv], kind="analysis")
deck = Presentation(charted / "presentation.pptx")
assert len(deck.slides) == 6
chart = next(shape.chart for slide in deck.slides for shape in slide.shapes if shape.has_chart)
assert {str(category.label): float(value) for category, value in zip(chart.plots[0].categories, chart.series[0].values)} == {"A": 30.0, "B": 10.0}
print("Three synthetic production PPT generation/edit/native-chart scenarios passed", flush=True)
