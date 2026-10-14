"""Bounded, fixed library operations. This process receives no service credentials."""

import json
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path


def check_package(path):
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as archive:
            items = archive.infolist()
            if len(items) > 5000 or sum(item.file_size for item in items) > 100_000_000:
                raise ValueError("文件展开后超过 100MB 或包含过多条目")
            if any("vbaProject" in item.filename or "embeddings/" in item.filename for item in items):
                raise ValueError("不执行或修改带宏/嵌入对象的文件，请提供普通文件或 VBA 源代码")
            names = [item.filename for item in items]
            if len(names) != len(set(names)) or any(
                name.startswith(("/", "\\")) or ".." in name.replace("\\", "/").split("/") for name in names
            ):
                raise ValueError("文件包包含重复或危险路径")


def table(path):
    import pandas as pd

    if path.suffix.lower() == ".csv":
        data = pd.read_csv(path, nrows=100001)
    else:
        data = pd.read_excel(path, nrows=100001)
    if len(data) > 100000 or len(data.columns) > 100:
        raise ValueError("当前支持最多 10 万行、100 列，请缩小数据范围")
    data.columns = [str(column) for column in data.columns]
    return data


def records(data, limit=200):
    return json.loads(data.head(limit).to_json(orient="records", date_format="iso", force_ascii=False))


def extract(path):
    check_package(path)
    suffix = path.suffix.lower()
    if suffix in {".csv", ".xlsx"}:
        data = table(path)
        return {
            "kind": "table",
            "rows": len(data),
            "columns": list(data.columns),
            "types": {str(k): str(v) for k, v in data.dtypes.items()},
            "missing": {str(k): int(v) for k, v in data.isna().sum().items()},
            "sample": records(data, 8),
            "text": "",
        }
    if suffix == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(path)
        if reader.is_encrypted or len(reader.pages) > 200:
            raise ValueError("不支持加密 PDF 或超过 200 页的 PDF")
        pages = []
        for index, page in enumerate(reader.pages):
            text = page.extract_text() or ""
            pages.append({"page": index + 1, "text": text[:15000]})
        outline = []

        def walk(items, level=0):
            for item in items:
                if isinstance(item, list):
                    walk(item, level + 1)
                else:
                    outline.append(
                        {
                            "title": str(item.title),
                            "page": reader.get_destination_page_number(item) + 1,
                            "level": level,
                        }
                    )

        walk(reader.outline)
        text = "\n".join(f"[第 {p['page']} 页]\n{p['text']}" for p in pages)
        scanned = not text.replace("\n", "").strip() or sum(len(p["text"].strip()) for p in pages) < 40
        return {
            "kind": "pdf",
            "pages": len(pages),
            "outline": outline[:300],
            "text": text[:100000],
            "scanned": scanned,
            "warnings": ["未提取到有效正文：扫描件需要 OCR，目前请提供可检索文本 PDF。"] if scanned else [],
        }
    if suffix == ".docx":
        from app.workbench.word.inspect import inspect_word

        return inspect_word(path)
    elif suffix == ".pptx":
        from pptx import Presentation

        deck = Presentation(path)
        text = "\n".join(
            f"[第 {i + 1} 页] " + "\n".join(s.text for s in slide.shapes if s.has_text_frame)
            for i, slide in enumerate(deck.slides)
        )
    else:
        text = path.read_text(encoding="utf-8-sig")
    return {"kind": suffix[1:], "text": text[:100000]}


def analyze(path, plan, output):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    import pandas as pd
    import seaborn as sns

    data = table(path)
    if plan.get("time_column"):
        column = plan["time_column"]
        if column not in data.columns:
            raise ValueError("日期字段不存在")
        dates = pd.to_datetime(data[column], errors="raise")
        periods = {"day": "D", "week": "W", "month": "M", "year": "Y"}
        data[column] = dates.dt.to_period(periods[plan.get("time_period", "month")]).astype(str)
    for condition in plan.get("filters", []):
        column = condition["column"]
        if column not in data.columns:
            raise ValueError(f"数据中没有字段：{column}")
        operation, value = condition.get("op", "eq"), condition.get("value")
        predicates = {
            "eq": lambda: data[column] == value,
            "ne": lambda: data[column] != value,
            "gt": lambda: data[column] > value,
            "ge": lambda: data[column] >= value,
            "lt": lambda: data[column] < value,
            "le": lambda: data[column] <= value,
            "contains": lambda: data[column].astype(str).str.contains(str(value), regex=False, na=False),
        }
        if operation not in predicates:
            raise ValueError("不支持的筛选操作")
        data = data[predicates[operation]()].copy()
    if data.empty:
        raise ValueError("筛选后没有数据，请调整条件")
    group, value = plan.get("group_by", []), plan.get("value")
    for column in [*group, *([value] if value else [])]:
        if column not in data.columns:
            raise ValueError(f"数据中没有字段：{column}")
    agg = plan.get("aggregation", "sum")
    if group:
        grouped = data.groupby(group, dropna=False)
        result = (
            (grouped[value].sum(min_count=1) if agg == "sum" else grouped[value].agg(agg)).reset_index()
            if value
            else grouped.size().reset_index(name="count")
        )
    elif value:
        result = pd.DataFrame({value: [getattr(data[value], agg)()]})
    else:
        result = data.describe(include="all").reset_index()
    if plan.get("sort_by") in result.columns:
        result = result.sort_values(plan["sort_by"], ascending=plan.get("ascending", False))
    result = result.head(plan.get("limit", 30))
    result.to_csv(output / "analysis.csv", index=False, encoding="utf-8-sig")
    result.to_excel(output / "analysis.xlsx", index=False)
    numeric = data.select_dtypes(include="number")
    statistics = {
        column: {
            "mean": float(np.mean(data[column].dropna().to_numpy(dtype=float)))
            if data[column].notna().any()
            else None,
            "count": int(data[column].count()),
        }
        for column in numeric.columns
    }
    plt.rcParams["font.sans-serif"] = ["Noto Sans CJK SC", "Microsoft YaHei", "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False
    figure, axes = plt.subplots(figsize=(10, 6))
    chart = plan.get("chart", "bar")
    x = plan.get("x") or (group[0] if group else None)
    y = plan.get("y") or value or "count"
    if chart in {"bar", "line"}:
        if x not in result.columns and group:
            x = group[0]
        if y not in result.columns:
            y = value if value in result.columns else "count"
    if chart == "heatmap":
        if numeric.shape[1] < 2:
            raise ValueError("相关性热力图需要至少两个数值字段")
        sns.heatmap(numeric.corr(), annot=True, ax=axes, cmap="Blues")
    elif chart in {"hist", "box", "scatter"}:
        if y not in data.columns or (chart == "scatter" and x not in data.columns):
            raise ValueError("图表需要明确有效的 X/Y 字段")
        if chart == "hist":
            sns.histplot(data=data, x=y, ax=axes)
        elif chart == "box":
            sns.boxplot(data=data, x=x if x in data.columns else None, y=y, ax=axes)
        else:
            sns.scatterplot(data=data, x=x, y=y, ax=axes)
    elif x in result.columns and y in result.columns:
        (sns.lineplot if chart == "line" else sns.barplot)(data=result, x=x, y=y, ax=axes)
        axes.tick_params(axis="x", rotation=30)
    else:
        raise ValueError("图表字段与计算结果不匹配，请明确 X/Y 或分组字段")
    axes.set_title(plan.get("title", "数据分析"))
    figure.tight_layout()
    figure.savefig(output / "chart.png", dpi=150)
    plt.close(figure)
    summary = {
        "rows_after_filter": len(data),
        "columns": list(result.columns),
        "table": records(result),
        "statistics": statistics,
        "plan": plan,
        "warnings": ["缺失值按 pandas 操作语义处理；相关性不能证明因果；金额与业务口径请复核。"],
    }
    (output / "metrics.json").write_text(
        json.dumps(summary, ensure_ascii=False, allow_nan=False, indent=2), encoding="utf-8"
    )
    import inspect

    script = (
        "import json\nfrom pathlib import Path\n"
        + "\n\n".join(inspect.getsource(function) for function in [table, records, analyze])
        + "\n"
    )
    script += f"plan = json.loads({json.dumps(json.dumps(plan, ensure_ascii=False))})\n"
    script += f"analyze(Path('source{path.suffix}'), plan, Path('.'))\n"
    (output / "analysis.py").write_text(script, encoding="utf-8")
    return summary


def render(plan, outputs, destination, sources):
    if plan.get("word") and (
        "docx" not in outputs or not any(Path(p).suffix.lower() == ".docx" for p in sources)
    ):
        raise ValueError("Word编辑计划需要一个目标docx输入和docx交付格式")
    produced, warnings = [], list(plan.get("warnings", []))
    title, summary = plan["title"], plan["summary"]
    sections = plan.get("sections", [])
    markdown = f"# {title}\n\n{summary}\n\n" + "\n\n".join(
        f"## {s['title']}\n\n{s['body']}" for s in sections
    )
    (destination / "report.md").write_text(markdown, encoding="utf-8")
    produced.append("report.md")
    if "docx" in outputs:
        from docx import Document

        candidates = [Path(p) for p in sources if Path(p).suffix.lower() == ".docx"]
        if len(candidates) > 1:
            raise ValueError("Word编辑任务请只选择一个目标docx文件")
        source = candidates[0] if candidates else None
        document = Document(source) if source else Document()
        if source and (plan.get("edits") or plan.get("word")):
            from app.workbench.word.edit import edit_word
            from app.workbench.word.update import update_fields

            log = edit_word(source, destination / "document.docx", plan.get("word"), plan.get("edits"))
            word = plan.get("word") or {}
            updated = update_fields(
                destination / "document.docx", word if word.get("toc") or word.get("page_numbers") else None
            )
            log["field_update"] = updated
            log["fields"] = updated["status"]
            if updated["status"] == "updated_by_libreoffice":
                log["warnings"] = [
                    warning for warning in log["warnings"] if not warning.startswith("目录／页码已写入字段")
                ]
                log["warnings"].append(
                    "目录／页码已由LibreOffice更新；Microsoft Word版本兼容与最终版式仍需核对。"
                )
            warnings.extend(log["warnings"])
            if updated.get("warning"):
                warnings.append(updated["warning"])
            (destination / "word-edit-log.json").write_text(
                json.dumps(log, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            produced.append("word-edit-log.json")
        else:
            if source:
                document.add_page_break()
            document.add_heading(title, 0)
            document.add_paragraph(summary)
            for section in sections:
                document.add_heading(section["title"], 1)
                document.add_paragraph(section["body"])
            document.save(destination / "document.docx")
        Document(destination / "document.docx")
        produced.append("document.docx")
    if "pptx" in outputs:
        from app.workbench.ppt.render import render_ppt
        ppt_result = render_ppt(plan, sources, destination)
        produced.extend(ppt_result["files"])
        warnings.extend(ppt_result["warnings"])
    if "xlsx" in outputs:
        import openpyxl
        import xlsxwriter

        source = next((Path(p) for p in sources if Path(p).suffix == ".xlsx"), None)
        if source and plan.get("edits"):
            book = openpyxl.load_workbook(source, keep_links=False)
            for edit in plan["edits"]:
                if edit.get("op") in {"set_cell", "set_formula"}:
                    cell = edit["cell"]
                    if not re.fullmatch(r"[A-Z]{1,3}[1-9][0-9]{0,5}", cell):
                        raise ValueError("单元格地址无效")
                    value = edit["value"]
                    if edit["op"] == "set_formula":
                        validate_formula(value)
                    elif isinstance(value, str) and value.startswith(("=", "+", "-", "@")):
                        value = "'" + value
                    if not edit.get("sheet") and len(book.sheetnames) > 1:
                        raise ValueError("多Sheet编辑必须明确目标Sheet")
                    book[edit.get("sheet") or book.sheetnames[0]][cell] = value
            book.save(destination / "workbook.xlsx")
        else:
            book = xlsxwriter.Workbook(
                destination / "workbook.xlsx", {"strings_to_formulas": False, "strings_to_urls": False}
            )
            bold = book.add_format({"bold": True, "bg_color": "#E8F4F0"})
            sheets = plan.get("sheets") or [
                {"name": "摘要", "columns": ["标题", "内容"], "rows": [[title, summary]]}
            ]
            for index, item in enumerate(sheets):
                sheet = book.add_worksheet(str(item.get("name", f"Sheet{index + 1}"))[:31])
                sheet.set_column(0, 20, 20)
                sheet.freeze_panes(1, 0)
                sheet.write_row(0, 0, item.get("columns", []), bold)
                for row_index, row in enumerate(item.get("rows", [])[:1000], 1):
                    sheet.write_row(row_index, 0, row[:100])
                for formula in item.get("formulas", [])[:100]:
                    validate_formula(formula["formula"])
                    sheet.write_formula(formula["cell"], formula["formula"], None, "")
            if (destination / "chart.png").exists():
                chart_sheet = book.add_worksheet("可视化")
                chart_sheet.insert_image(
                    "A1", str(destination / "chart.png"), {"x_scale": 0.65, "y_scale": 0.65}
                )
            book.close()
        openpyxl.load_workbook(destination / "workbook.xlsx", read_only=True, keep_links=False).close()
        produced.append("workbook.xlsx")
    if "vba" in outputs or plan.get("vba"):
        if not plan.get("vba"):
            raise ValueError("模型没有提供 VBA，请补充 Office 版本和宏需求")
        (destination / "module.bas").write_text(plan["vba"], encoding="utf-8-sig")
        (destination / "VBA-README.md").write_text(
            plan.get("vba_instructions", "")
            + "\n\n此代码未在 Microsoft Office 中编译/运行。请在隔离测试副本导入、编译并运行测试。不要对原始业务文件直接运行。",
            encoding="utf-8",
        )
        produced.extend(["module.bas", "VBA-README.md"])
        warnings.append("VBA 是源代码交付，未通过 Office 编译或运行验收。")
    converter = shutil.which("libreoffice")
    validations = {}
    for name in produced.copy():
        path = destination / name
        checks = {"structure": "passed", "visual": "not_available", "formula": "not_applicable"}
        if path.suffix == ".xlsx" and converter:
            import openpyxl

            recalculated = destination / "recalculated"
            recalculated.mkdir(exist_ok=True)
            recalculation = subprocess.run(
                [
                    converter,
                    f"-env:UserInstallation={(destination / 'lo-profile').as_uri()}",
                    "--headless",
                    "--convert-to",
                    "xlsx",
                    "--outdir",
                    str(recalculated),
                    str(path),
                ],
                capture_output=True,
                timeout=45,
                check=False,
            )
            cached = recalculated / name
            if cached.exists() and not recalculation.returncode:
                book = openpyxl.load_workbook(cached, data_only=True, read_only=True)
                errors = [
                    cell.value for sheet in book for row in sheet for cell in row if cell.data_type == "e"
                ]
                book.close()
                if errors:
                    raise ValueError("Excel 重算发现错误：" + ", ".join(str(e) for e in errors[:5]))
                shutil.copyfile(cached, path)
                checks["formula"] = "recalculated_and_checked"
        if converter and path.suffix in {".docx", ".pptx", ".xlsx"}:
            native_word_pdf = (
                path.name == "document.docx"
                and (destination / "word-edit-log.json").exists()
                and path.with_suffix(".pdf").exists()
            )
            process = (
                None
                if native_word_pdf
                else subprocess.run(
                    [
                        converter,
                        f"-env:UserInstallation={(destination / 'lo-profile').as_uri()}",
                        "--headless",
                        "--convert-to",
                        "pdf",
                        "--outdir",
                        str(destination),
                        str(path),
                    ],
                    capture_output=True,
                    timeout=45,
                    check=False,
                )
            )
            pdf = path.with_suffix(".pdf")
            checks["visual"] = (
                "rendered"
                if pdf.exists() and (process is None or not process.returncode)
                else "render_failed"
            )
            if pdf.exists():
                produced.append(pdf.name)
        if path.suffix == ".xlsx":
            if checks["formula"] != "recalculated_and_checked":
                checks["formula"] = "unverified"
                warnings.append("工作簿结构已检查；公式需在 Excel/重算引擎中复核，不能把默认缓存值视为结果。")
        validations[name] = checks
        if name == "presentation.pptx":
            checks.update(ppt_result["validation"])
        if name == "document.docx" and (destination / "word-edit-log.json").exists():
            log = json.loads((destination / "word-edit-log.json").read_text(encoding="utf-8"))
            checks["fields"] = log["fields"]
            checks["microsoft_word"] = "unverified"
    return {"files": list(dict.fromkeys(produced)), "warnings": warnings, "validation": validations}


def validate_formula(value):
    if not isinstance(value, str) or not value.startswith("=") or len(value) > 1000:
        raise ValueError("公式无效")
    if any(
        part in value.lower() for part in ["[", "]", "http", "file:", "|", "webservice", "hyperlink", "dde"]
    ):
        raise ValueError("不支持外部链接或网络公式")
    functions = re.findall(r"([A-Z][A-Z0-9_.]*)\s*\(", value.upper())
    if set(functions) - {
        "SUM",
        "AVERAGE",
        "COUNT",
        "COUNTA",
        "MIN",
        "MAX",
        "IF",
        "IFERROR",
        "ROUND",
        "SUMIF",
        "SUMIFS",
        "COUNTIF",
        "COUNTIFS",
        "ABS",
    }:
        raise ValueError("公式函数不在当前已支持范围")


def main():
    if sys.platform != "win32":
        import resource

        resource.setrlimit(resource.RLIMIT_CPU, (85, 85))
        resource.setrlimit(resource.RLIMIT_FSIZE, (40_000_000, 40_000_000))
    request, response = Path(sys.argv[1]), Path(sys.argv[2])
    try:
        payload = json.loads(request.read_text(encoding="utf-8"))
        action = payload["action"]
        if action == "extract":
            result = extract(Path(payload["path"]))
        elif action == "analyze":
            result = analyze(Path(payload["path"]), payload["plan"], Path(payload["output"]))
        elif action == "render":
            result = render(
                payload["plan"], payload["outputs"], Path(payload["output"]), payload.get("sources", [])
            )
        elif action == "data_inspect":
            from app.workbench.data.readers import inspect_source

            result = inspect_source(Path(payload["path"]))
        elif action == "data_report":
            if sys.platform != "win32":
                import resource

                resource.setrlimit(resource.RLIMIT_AS, (800_000_000, 800_000_000))
            from app.workbench.data.engine import execute
            from app.workbench.data.workbook import generate

            result = generate(
                execute([Path(p) for p in payload["paths"]], payload["plan"]),
                payload["plan"],
                Path(payload["output"]),
            )
        else:
            raise ValueError("Unsupported processing action")
        response.write_text(json.dumps(result, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    except Exception as error:
        response.write_text(
            json.dumps({"error": str(error)[:500] or type(error).__name__}, ensure_ascii=False),
            encoding="utf-8",
        )
        raise SystemExit(1)


if __name__ == "__main__":
    main()
