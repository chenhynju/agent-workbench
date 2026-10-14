"""Fixed existing Office renderer receives reviewed narrative and real metrics."""
import hashlib

from app.store import connection
from app.workbench.data.lifecycle import register_file
from app.workbench.process import invoke
from app.workbench.storage import directory


def metric_rows(value, prefix=""):
    result = []
    if isinstance(value, dict):
        for key, item in value.items():
            if key in {"runtime", "errors", "predictions", "row_ids", "frozen", "frozen_sha256"}:
                continue
            name = prefix + "." + key if prefix else key
            if isinstance(item, dict):
                result.extend(metric_rows(item, name))
            elif isinstance(item, (int, float)) and not isinstance(item, bool):
                result.append([name, item])
            elif key == "explained_variance_ratio" and isinstance(item, list):
                result.extend([[name + "." + str(i+1), number] for i, number in enumerate(item)])
    return result[:200]


def export(report_id, version_id, principal, reviewed, facts):
    if not reviewed["review"]["accepted"]:
        return {"status": "review_required", "files": []}
    target = directory(report_id)
    narrative = reviewed["report"]
    sections = [{"title": "适用边界", "body": "\n".join(narrative["limitations"])}, {"title": "证据任务", "body": "\n".join(narrative["evidence"])}]
    plan = {"title": "机器学习实验报告", "summary": narrative["summary"], "sections": sections,
            "sheets": [{"name": "真实执行指标", "columns": ["指标", "数值"], "rows": metric_rows(facts)}],
            "warnings": ["报告复用了现有Office固定生成工具；本次Microsoft Office/WPS兼容及版式验收未执行，标记BLOCKED。"]}
    result = invoke({"action": "render", "plan": plan, "outputs": ["xlsx", "docx", "pptx"], "output": str(target), "sources": []}, timeout=180)
    files = []
    for name in ("workbook.xlsx", "document.docx", "presentation.pptx", "report.md"):
        path = target / name
        if not path.is_file():
            raise ValueError("report_expected_artifact_missing")
        checksum = hashlib.sha256(path.read_bytes()).hexdigest()
        with connection(principal) as db:
            register_file(db, version_id, principal, str(path), "report", job_id=facts["job_ids"][0], expected_hash=checksum)
        files.append({"name": name, "sha256": checksum, "size": path.stat().st_size})
    return {"status": "generated", "files": files, "validation": result, "office_compatibility": "BLOCKED_NOT_RUN_THIS_EXPORT"}
