import csv
import hashlib
import math
import re
import zipfile
from datetime import date, datetime
from xml.etree import ElementTree

import openpyxl

from app.workbench.runner import check_package


def text_value(value):
    if value is None:
        return None
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("源表含非有限数值")
    return str(value)


def read_source(path, spec, max_rows=100000):
    check_package(path)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    values, row_ids = [], []
    if path.suffix.lower() == ".csv":
        if spec.sheet is not None:
            raise ValueError("CSV没有Sheet，请删除Sheet选择")
        with path.open(encoding=spec.encoding, newline="") as stream:
            reader = csv.reader(stream)
            for _ in range(spec.header_row - 1):
                next(reader, None)
            header = next(reader, None)
            if header is None:
                raise ValueError("CSV没有表头")
            for number, row in enumerate(reader, spec.header_row + 1):
                if len(row) != len(header):
                    raise ValueError(f"CSV第{number}行列数与表头不一致")
                if len(values) >= max_rows:
                    raise ValueError("全部输入合计超过10万行")
                if (len(values) + 1) * len(header) > 500000:
                    raise ValueError("CSV超过50万单元格预算")
                values.append([item if item != "" else None for item in row])
                row_ids.append(f"{digest}:csv:{number}")
    elif path.suffix.lower() == ".xlsx":
        book = openpyxl.load_workbook(path, read_only=True, data_only=False, keep_links=False)
        try:
            if spec.sheet is None and len(book.sheetnames) > 1:
                raise ValueError("多Sheet工作簿必须明确选择Sheet")
            sheet_name = spec.sheet or book.sheetnames[0]
            if sheet_name not in book.sheetnames:
                raise ValueError("选择的Sheet不存在")
            sheet = book[sheet_name]
            if sheet.sheet_state != "visible" and not spec.include_hidden:
                raise ValueError("隐藏Sheet需明确允许后读取")
            if sheet.max_row > max_rows + spec.header_row or sheet.max_column > 100:
                raise ValueError("Sheet使用范围超过10万行或100列，请清理空白格式范围")
            ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
            with zipfile.ZipFile(path) as archive:
                workbook = ElementTree.fromstring(archive.read("xl/workbook.xml"))
                rels = ElementTree.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
                node = next(n for n in workbook.iter(ns + "sheet") if n.get("name") == sheet_name)
                rid = node.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
                relationship = next(n for n in rels if n.get("Id") == rid)
                target = relationship.get("Target", "")
                if relationship.get("TargetMode") == "External" or ":" in target or ".." in target.split("/"):
                    raise ValueError("Sheet关系不是受支持的内部资源")
                location = target.lstrip("/") if target.startswith("/") else "xl/" + target
                cells = 0
                with archive.open(location) as stream:
                    for event, element in ElementTree.iterparse(stream, events=("start", "end")):
                        if event == "end":
                            element.clear()
                            continue
                        if element.tag == ns + "c":
                            cells += 1
                            address = element.get("r", "A1")
                            match = re.fullmatch(r"([A-Z]+)([0-9]+)", address)
                            if (
                                not match
                                or openpyxl.utils.column_index_from_string(match[1]) > 100
                                or int(match[2]) > max_rows + spec.header_row
                                or cells > 500000
                            ):
                                raise ValueError("Sheet实际范围超过100列／10万行或50万单元格预算")
                        if (
                            element.tag == ns + "mergeCell"
                            and max(map(int, re.findall(r"\d+", element.get("ref", "0")))) >= spec.header_row
                        ):
                            raise ValueError("当前清洗不猜测合并表头或合并数据，请提供平面表格")
                        if element.tag == ns + "sheetProtection" and element.get("sheet", "0") not in {
                            "0",
                            "false",
                            "off",
                        }:
                            raise ValueError("不自动处理受保护Sheet，请提供可编辑数据副本")
                        if (
                            element.tag in {ns + "row", ns + "col"}
                            and element.get("hidden", "0") not in {"0", "false", "off"}
                            and not spec.include_hidden
                        ):
                            raise ValueError("源表有隐藏行／列，请明确是否纳入")
            header = [
                text_value(cell.value)
                for cell in next(sheet.iter_rows(min_row=spec.header_row, max_row=spec.header_row))
            ]
            for number, row in enumerate(sheet.iter_rows(min_row=spec.header_row + 1), spec.header_row + 1):
                if any(cell.data_type in {"f", "e"} for cell in row):
                    raise ValueError("源数据含公式或错误值，请先在目标办公套件重算并提供静态数值副本")
                if all(cell.value is None for cell in row):
                    continue
                values.append([text_value(cell.value) for cell in row])
                row_ids.append(f"{digest}:{sheet_name}:{number}")
        finally:
            book.close()
    else:
        raise ValueError("清洗输入只支持CSV/XLSX")
    if not header or len(header) > 100 or any(not name or not str(name).strip() for name in header):
        raise ValueError("表头为空或超过100列")
    if any(len(str(name)) > 100 for name in header):
        raise ValueError("列名长度超过100，请提供明确短列名")
    if len(set(header)) != len(header):
        raise ValueError("表头重复，请先明确列名")
    if any(name.startswith("__wb_") for name in header):
        raise ValueError("源表列名使用了保留前缀__wb_")
    if not values:
        raise ValueError("数据表没有业务行")
    return header, [{**dict(zip(header, row)), "__wb_row_id": row_id} for row, row_id in zip(values, row_ids)]


def inspect_source(path):
    if path.suffix.lower() == ".xlsx":
        check_package(path)
        book = openpyxl.load_workbook(path, read_only=True, data_only=False, keep_links=False)
        try:
            return {
                "sheets": [
                    {
                        "name": s.title,
                        "visible": s.sheet_state == "visible",
                        "rows": s.max_row,
                        "columns": [
                            (str(text_value(c.value))[:100] if c.value is not None else None)
                            for c in next(s.iter_rows(min_row=1, max_row=1))
                        ][:100],
                    }
                    for s in book.worksheets[:20]
                ],
                "sheet_count": len(book.sheetnames),
            }
        finally:
            book.close()
    from app.workbench.data.contracts import Source

    columns, rows = read_source(path, Source(index=0))
    return {
        "sheets": [
            {
                "name": None,
                "rows": len(rows),
                "columns": columns,
                "sample": [
                    {
                        k: str(v)[:100] if v is not None else None
                        for k, v in row.items()
                        if not k.startswith("__wb_")
                    }
                    for row in rows[:4]
                ],
            }
        ],
        "sheet_count": 1,
    }
