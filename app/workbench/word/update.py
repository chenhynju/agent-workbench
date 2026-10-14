import json
import os
import shutil
import signal
import subprocess
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn


def signature(path):
    document = Document(path)
    return {
        "images": len(document.inline_shapes),
        "sections": len(document.sections),
        "tables": len(list(document.element.iter(qn("w:tbl")))),
        "external_links": sum(
            node.get(qn("r:id")) is not None for node in document.element.iter(qn("w:hyperlink"))
        ),
    }


def update_fields(path, requested):
    if not requested:
        return {"status": "not_requested"}
    if not shutil.which("libreoffice") or not Path("/usr/bin/python3").exists():
        return {"status": "pending_update", "warning": "当前没有可用排版引擎；在Word更新目录与页码后核对。"}
    folder = path.parent / "field-update"
    folder.mkdir(exist_ok=True)
    target, report = folder / path.name, folder / "result.json"
    script = Path(__file__).with_name("office_fields.py")
    try:
        process = subprocess.Popen(
            ["/usr/bin/python3", str(script), str(path), str(target), str(report)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            start_new_session=True,
        )
        try:
            process.communicate(timeout=60)
        finally:
            try:
                os.killpg(process.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            process.wait(timeout=5)
        if process.returncode or not target.exists() or not report.exists():
            return {
                "status": "pending_update",
                "warning": "目录／页码自动更新失败，保留编辑副本；请在Word更新域并核对。",
            }
        metadata = json.loads(report.read_text(encoding="utf-8"))
        if signature(path) != signature(target):
            return {
                "status": "pending_update",
                "warning": "排版转换改变文档对象数量，未采用转换副本；请在Word更新域。",
            }
        if requested.get("toc") and metadata.get("indexes", 0) < 1:
            return {
                "status": "pending_update",
                "warning": "排版引擎未识别到目录，未采用转换副本；请在Word核对目录域。",
            }
        shutil.copyfile(target, path)
        if target.with_suffix(".pdf").exists():
            shutil.copyfile(target.with_suffix(".pdf"), path.with_suffix(".pdf"))
        return metadata
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return {"status": "pending_update", "warning": "目录／页码更新未完成；保留编辑副本并在Word更新域。"}
