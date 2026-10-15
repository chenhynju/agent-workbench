"""Production acceptance on synthetic, operator-authorized inputs only."""

import json
import re
import sys
import time
import uuid
from pathlib import Path

import requests

BASE = "https://agent.purelamp.uk/api/v1"
OUTPUT = Path("data/live-office-acceptance")
OUTPUT.mkdir(parents=True, exist_ok=True)
sys.stdout.reconfigure(encoding="utf-8")


def main():
    credentials = Path("production-login.local.txt").read_text(encoding="utf-8-sig")
    password = re.search(r"(?m)^密码\s*[：:]\s*(.+)$", credentials).group(1).strip()
    session = requests.Session()
    session.headers.update({"Origin": "https://agent.purelamp.uk"})

    def call(method, path, **kwargs):
        response = session.request(method, BASE + path, timeout=90, **kwargs)
        if not response.ok:
            raise RuntimeError(f"{method} {path}: HTTP {response.status_code}, {response.text[:300]}")
        return response

    call("POST", "/auth/login", json={"email": "owner@agent.purelamp.uk", "password": password})
    profile = call("GET", "/users/me").json()
    session.headers["x-organization-id"] = profile["organizations"][0]["id"]
    capabilities = call("GET", "/workbench/capabilities").json()
    calendar = call("GET", "/calendar/status").json()
    print(json.dumps({"capabilities": capabilities, "calendar": calendar}, ensure_ascii=False), flush=True)

    def upload(name, content):
        return call("POST", "/workbench/assets", files={"file": (name, content)}).json()["id"]

    def task(kind, goal, outputs, assets=None, context=""):
        identifier = call(
            "POST",
            "/workbench/tasks",
            json={
                "kind": kind,
                "goal": goal,
                "outputs": outputs,
                "assets": assets or [],
                "context": context,
                "timezone": "Asia/Shanghai",
            },
            headers={"Idempotency-Key": str(uuid.uuid4())},
        ).json()["id"]
        print(json.dumps({"task_created": identifier, "kind": kind}), flush=True)
        for _ in range(100):
            detail = call("GET", f"/workbench/tasks/{identifier}").json()
            if detail["status"] in {"completed", "failed", "waiting_input", "cancelled"}:
                break
            time.sleep(3)
        if detail["status"] != "completed":
            raise RuntimeError(
                f"Task {identifier}: {detail['status']}, {detail.get('error')}, {detail.get('result')}"
            )
        folder = OUTPUT / identifier
        folder.mkdir(exist_ok=True)
        for artifact in detail["artifacts"]:
            body = call("GET", f"/workbench/artifacts/{artifact['id']}").content
            (folder / artifact["name"]).write_bytes(body)
        (folder / "acceptance.json").write_text(
            json.dumps(detail, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(
            json.dumps(
                {
                    "task_completed": identifier,
                    "files": [a["name"] for a in detail["artifacts"]],
                    "usage": detail["usage"],
                    "warnings": detail["result"].get("warnings"),
                },
                ensure_ascii=False,
            ),
            flush=True,
        )
        return detail, folder

    office, folder = task(
        "office",
        "根据以下合成资料制作6页项目汇报PPT、一份Word简报和Excel预算表。预算表包含项目、金额两列，第一项100、第二项200，总计单元格使用SUM公式。不要提问。",
        ["docx", "pptx", "xlsx"],
        context="合成测试资料：项目Alpha已完成登录API及10项测试；下一步完善文件导入。负责人张三，计划10月20日前完成。预算软件100元、服务200元。",
    )
    asset = upload("sales.csv", "region,revenue\nA,10\nA,20\nB,7\nB,3\n".encode())
    analysis, _ = task(
        "analysis",
        "按region分组对revenue求和，绘制柱状图，生成Excel和分析结果。不需要业务口径询问。",
        ["charts", "xlsx"],
        [asset],
    )
    table = analysis["result"]["analysis"]["table"]
    assert {row["region"]: row["revenue"] for row in table} == {"A": 30, "B": 10}, table
    pdf = folder / "document.pdf"
    if pdf.exists():
        asset = upload("project.pdf", pdf.read_bytes())
        task("pdf", "概括PDF内容，标注来源页码，并说明是否存在目录。", ["docx", "markdown"], [asset])
    task(
        "minutes",
        "整理为会议纪要，包含议题、决定、待办、负责人和期限；没有说出的内容标为待确认。",
        ["docx"],
        context="合成会议记录：张三：文件导入下周优先开发。李四：我负责测试，10月20日交付。张三：同意。预算暂不决定，下次讨论。",
    )
    task(
        "vba",
        "为Excel编写完整VBA宏：遍历当前工作簿工作表，按表汇总B列数值到新的汇总表；使用Option Explicit、跳过汇总表、错误处理和测试说明。输出可导入的bas代码。",
        ["vba"],
    )
    print("Synthetic production acceptance completed", flush=True)


if __name__ == "__main__":
    main()
