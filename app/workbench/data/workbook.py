import csv
import json
import re
import zipfile
from datetime import datetime
from decimal import Decimal

import openpyxl
import xlsxwriter

from app.workbench.data.contracts import DataPlan


def generate(result, plan, output):
    plan = DataPlan.model_validate(plan)
    output.mkdir(parents=True, exist_ok=True)
    path = output / "report.xlsx"
    if any(
        len(str(value)) > 30000
        for row in result["rows"] + result["original_rows"]
        for value in row.values()
        if value is not None
    ):
        raise ValueError("单元格文本过长，当前不截断Excel内容")
    book = xlsxwriter.Workbook(path, {"strings_to_formulas": False, "strings_to_urls": False})
    book.set_properties(
        {"title": plan.title, "comments": "Snapshot report; native charts and formulas are editable."}
    )
    heading = book.add_format(
        {"bold": True, "font_color": "#FFFFFF", "bg_color": "#176B53", "text_wrap": True}
    )
    text = book.add_format({"font_name": "Arial", "font_size": 11})
    number = book.add_format({"num_format": "#,##0.######", "font_name": "Arial", "font_size": 11})
    metric_formats = {
        m.label: book.add_format(
            {
                "num_format": "#,##0"
                if m.aggregation == "count" or m.decimals == 0
                else "#,##0." + "0" * m.decimals,
                "font_name": "Arial",
                "font_size": 11,
            }
        )
        for m in plan.metrics
    }
    date_format = book.add_format({"num_format": "yyyy-mm-dd", "font_name": "Arial", "font_size": 11})
    title = book.add_format({"bold": True, "font_size": 18, "font_color": "#176B53"})
    body = book.add_format({"text_wrap": True, "valign": "top", "font_size": 11})
    wrapped_text = book.add_format({"text_wrap": True, "valign": "top", "font_name": "Arial", "font_size": 11})
    description = book.add_worksheet("说明")
    description.set_column("A:A", 25)
    description.set_column("B:B", 95)
    description.write("A1", plan.title, title)
    notes = [
        ("更新方式", "快照报表。修改明细后请沿用方案重新执行；修改汇总值可在办公套件中更新原生图表。"),
        (
            "数据范围",
            f"主表输入{result['input_rows']}行，结果{result['output_rows']}行，全部来源读取{result['source_rows_loaded']}行。",
        ),
        ("计算口径", "指标按每组汇总后四舍五入；count统计非空值。省略缺失值须由确认方案允许。"),
        ("异常记录", f"{len(result['issues'])}条候选或隔离记录，详见异常Sheet；候选重复不等于自动删除。"),
        ("原生对象", "按方案生成数据表，选择图表时引用真实单元格；可相加指标的合计使用SUM公式。"),
        ("来源定位", "来源行字段给出输入编号、Sheet与原行号；完整来源标识保存在数据包和处理记录。"),
        ("兼容验收", "WPS与Microsoft Office需分别完成打开、编辑、重算、保存重开；未验收不算正式通过。"),
    ] + [("已确认假设", note) for note in plan.assumptions]
    for index, (label, content) in enumerate(notes, 3):
        description.write(index, 0, label, heading)
        description.write(index, 1, content, body)
        description.set_row(index, 42)
    description.set_landscape()
    description.fit_to_pages(1, 1)

    def exact_number(value):
        decimal_value = Decimal(str(value))
        number_value = float(decimal_value)
        if (
            not decimal_value.is_finite()
            or abs(decimal_value) > Decimal("1e12")
            or Decimal(str(number_value)) != decimal_value
        ):
            raise ValueError("数值超出当前Excel精度范围，请明确舍入精度，不静默截断")
        return number_value

    def write_table(name, columns, rows, numeric=(), dates=(), formats=None):
        sheet = book.add_worksheet(name)
        source_header = "来源行"
        while source_header.casefold() in {column.casefold() for column in columns if column != "__wb_row_id"}:
            source_header = "处理" + source_header
        headers = [source_header if column == "__wb_row_id" else column for column in columns]
        if len({header.casefold() for header in headers}) != len(headers):
            raise ValueError("Excel原生表格表头存在大小写冲突，请在原文件明确调整列名")
        sheet.freeze_panes(1, 0)
        sheet.set_column(0, len(columns) - 1, 20)
        sheet.set_row(0, 30)
        for column, label in enumerate(columns):
            sheet.write(0, column, headers[column], heading)
            if label == "__wb_row_id":
                sheet.set_column(column, column, 30)
        for index, row in enumerate(rows, 1):
            for col, label in enumerate(columns):
                value = row.get(label)
                if value is None:
                    sheet.write_blank(index, col, None, text)
                elif label in numeric:
                    sheet.write_number(index, col, exact_number(value), (formats or {}).get(label, number))
                elif label in dates:
                    sheet.write_datetime(index, col, datetime.fromisoformat(str(value)), date_format)
                else:
                    if label == "__wb_row_id":
                        value = source_label(value)
                    sheet.write_string(index, col, str(value), (formats or {}).get(label, text))
        if rows:
            sheet.add_table(
                0,
                0,
                len(rows),
                len(columns) - 1,
                {
                    "columns": [{"header": header} for header in headers],
                    "style": "Table Style Medium 2",
                },
            )
        sheet.set_landscape()
        sheet.fit_to_pages(1, 0)
        sheet.repeat_rows(0)
        sheet.print_area(0, 0, max(len(rows), 1), len(columns) - 1)
        return sheet

    def source_label(value):
        parts = str(value).split(":")
        return f"输入{int(parts[0]) + 1} {parts[2]} 第{parts[-1]}行"

    write_table("原始明细", result["original_columns"] + ["__wb_row_id"], result["original_rows"])
    clean = write_table(
        "清洗明细",
        result["columns"] + ["__wb_row_id"],
        result["rows"],
        result["numeric_columns"],
        result["date_columns"],
    )
    clean.set_column(len(result["columns"]), len(result["columns"]), 25)
    reasons = {"duplicate_candidate": "重复候选", "cast_quarantined": "转换失败已隔离", "date_quarantined": "日期失败已隔离", "derive_quarantined": "计算失败已隔离", "join_unmatched": "关联未匹配"}
    issue_rows = [
        {"来源行": source_label(i["row_id"]), "问题": reasons.get(i["reason"], i["reason"]), "详情": i.get("detail", "")} for i in result["issues"]
    ]
    issues = write_table("异常", ["来源行", "问题", "详情"], issue_rows, formats={"详情": wrapped_text})
    issues.set_column("A:A", 30)
    issues.set_column("B:B", 28)
    issues.set_column("C:C", 65)
    for index, row in enumerate(issue_rows, 1):
        issues.set_row(index, max(30, 18 * ((len(str(row["详情"])) + 45) // 46)))
    controls = [
        {
            "指标": c["metric"],
            "来源总计": c["source_total"],
            "预期分组总计": c["expected_group_total"],
            "实际分组总计": c["group_total"],
            "舍入差异": c["rounding_delta"],
            "核对结果": "通过",
        }
        for c in result["controls"]
    ]
    write_table(
        "核对",
        ["指标", "来源总计", "预期分组总计", "实际分组总计", "舍入差异", "核对结果"],
        controls,
        ["来源总计", "预期分组总计", "实际分组总计", "舍入差异"],
    )
    formulas = {}
    if result["report_columns"]:
        labels = [metric.label for metric in plan.metrics]
        sheet = write_table(
            "汇总",
            result["report_columns"],
            result["report"],
            labels + [c for c in plan.group_by if c in result["numeric_columns"]],
            formats=metric_formats,
        )
        last = len(result["report"])
        if plan.group_by:
            sheet.write(last + 2, 0, "合计（可相加指标）", heading)
        for metric in plan.metrics:
            if metric.aggregation in {"sum", "count"}:
                column = result["report_columns"].index(metric.label)
                value = sum(
                    (
                        Decimal(str(row[metric.label]))
                        for row in result["report"]
                        if row[metric.label] is not None
                    ),
                    Decimal(0),
                )
                formula = f"=SUM({xlsxwriter.utility.xl_range(1, column, last, column)})"
                sheet.write_formula(
                    last + 2, column, formula, metric_formats[metric.label], exact_number(value)
                )
                formulas[xlsxwriter.utility.xl_rowcol_to_cell(last + 2, column)] = {
                    "formula": formula,
                    "cached": str(value),
                }
        sheet.print_area(0, 0, last + 2 if formulas or plan.group_by else last, len(result["report_columns"]) - 1)
        if plan.chart != "none" and plan.metrics:
            numeric_categories = plan.chart == "scatter"
            if numeric_categories and (
                len(plan.group_by) != 1 or plan.group_by[0] not in result["numeric_columns"]
            ):
                raise ValueError("散点图必须使用一个明确的数值分组字段")
            chart = book.add_chart({"type": "column" if plan.chart == "bar" else plan.chart})
            category_col = 0
            if len(plan.group_by) != 1:
                category_col = len(result["report_columns"])
                sheet.write(0, category_col, "图表分组", heading)
                sheet.set_column(category_col, category_col, 30)
                for index, row in enumerate(result["report"], 1):
                    sheet.write_string(
                        index,
                        category_col,
                        " / ".join(f"{c}={row[c]}" for c in plan.group_by) or "全部数据",
                        text,
                    )
            for metric in plan.metrics:
                if metric.label != (plan.chart_metric or plan.metrics[0].label):
                    continue
                col = result["report_columns"].index(metric.label)
                chart.add_series(
                    {
                        "name": ["汇总", 0, col],
                        "categories": ["汇总", 1, category_col, last, category_col],
                        "values": ["汇总", 1, col, last, col],
                    }
                )
            chart.set_title({"name": plan.title})
            chart.set_style(10)
            chart.show_blanks_as("gap")
            chart.set_size({"width": 850, "height": 430})
            graph = book.add_worksheet("图表")
            graph.insert_chart("B2", chart)
            graph.set_landscape()
            graph.fit_to_pages(1, 1)
            graph.print_area("A1:P26")
    book.close()
    stored = openpyxl.load_workbook(path, read_only=True, data_only=False, keep_links=False)
    try:
        with zipfile.ZipFile(path) as archive:
            actual_chart_count = sum(
                bool(re.fullmatch(r"xl/charts/chart\d+\.xml", name)) for name in archive.namelist()
            )
        if any(cell.data_type == "e" for sheet in stored for row in sheet for cell in row):
            raise ValueError("生成工作簿含公式错误")
        if plan.chart != "none" and plan.metrics and actual_chart_count != 1:
            raise ValueError("原生图表结构检查失败")
        for cell, item in formulas.items():
            if stored["汇总"][cell].value != item["formula"]:
                raise ValueError("公式结构核对失败")
    finally:
        stored.close()
    machine = {
        "columns": result["columns"],
        "numeric_columns": result["numeric_columns"],
        "date_columns": result["date_columns"],
        "rows": result["rows"],
        "content_hash": result["content_hash"],
    }
    (output / "dataset.json").write_text(json.dumps(machine, ensure_ascii=False, indent=2), encoding="utf-8")
    with (output / "cleaned.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=result["columns"])
        writer.writeheader()
        for row in result["rows"]:
            writer.writerow(
                {
                    column: (
                        "'" + value
                        if isinstance(value := row.get(column), str)
                        and value.lstrip().startswith(("=", "+", "-", "@"))
                        and column not in result["numeric_columns"]
                        else value
                    )
                    for column in result["columns"]
                }
            )
    validation = {
        "structure": "passed",
        "native_charts": "passed" if actual_chart_count else "not_requested",
        "independent_controls": "passed" if controls else "not_requested",
        "formula": "cached_reference_checked" if formulas else "not_requested",
        "wps": "not_run",
        "microsoft_office": "not_run",
        "acceptance": "awaiting_compatibility",
    }
    manifest = {
        "plan": plan.model_dump(),
        "steps": result["steps"],
        "controls": result["controls"],
        "input_rows": result["input_rows"],
        "output_rows": result["output_rows"],
        "issues": result["issues"],
        "content_hash": result["content_hash"],
        "formulas": formulas,
        "validation": validation,
        "csv_note": "CSV文本前缀已做表格安全转义；机器学习需使用保留原值的dataset.json。",
    }
    (output / "processing-log.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    if any(file.stat().st_size > 20_000_000 for file in output.iterdir() if file.is_file()):
        raise ValueError("产物超过20MB，不截断数据，请缩小输入范围")
    return {
        "files": ["report.xlsx", "dataset.json", "cleaned.csv", "processing-log.json"],
        "validation": validation,
        "report_columns": result["report_columns"],
        "report": result["report"],
        "issues_count": len(result["issues"]),
        "input_rows": result["input_rows"],
        "output_rows": result["output_rows"],
        "content_hash": result["content_hash"],
    }
