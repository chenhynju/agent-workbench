import hashlib
import json
import math
from collections import defaultdict
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

import pandas as pd

from app.workbench.data.contracts import DataPlan
from app.workbench.data.readers import read_source


def decimal(value):
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        raise ValueError("数值无效或含不明确的千位分隔符／单位") from None
    if not number.is_finite() or abs(number) > Decimal("1e12"):
        raise ValueError("数值非有限或超过当前Excel报表精度范围")
    return number


def normalized(value):
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, float) and math.isnan(value):
        return None
    if hasattr(value, "item"):
        return normalized(value.item())
    return value


def execute(paths, plan):
    plan = DataPlan.model_validate(plan)
    if plan.questions:
        raise ValueError("计划仍有待回答问题，不能执行")
    cache, total, total_cells = {}, 0, 0

    def load(spec):
        nonlocal total, total_cells
        if spec.index >= len(paths):
            raise ValueError("计划来源索引越界")
        key = spec.model_dump_json()
        if key not in cache:
            columns, rows = read_source(paths[spec.index], spec, 100000 - total)
            total += len(rows)
            total_cells += len(rows) * len(columns)
            if total > 100000:
                raise ValueError("全部输入合计超过10万行")
            if total_cells > 500000:
                raise ValueError("全部输入合计超过50万单元格")
            for row in rows:
                row["__wb_row_id"] = str(spec.index) + ":" + row["__wb_row_id"]
            cache[key] = columns, rows
        return cache[key]

    if len({s.model_dump_json() for s in plan.sources}) != len(plan.sources):
        raise ValueError("不能重复追加同一个输入范围")
    columns, initial = load(plan.sources[0])
    columns, rows = list(columns), [dict(row) for row in initial]
    for source in plan.sources[1:]:
        other_columns, other_rows = load(source)
        if set(columns) != set(other_columns):
            raise ValueError("追加源表字段不一致，请先提供统一列名或拆分任务")
        rows.extend(dict(row) for row in other_rows)
    original_rows = [dict(row) for row in rows]
    original_columns = list(columns)
    issues, steps, date_columns = [], [], []

    def require(names):
        if any(name not in columns for name in names):
            raise ValueError("计划引用不存在的列：" + ", ".join(str(n) for n in names if n not in columns))

    if plan.join:
        join = plan.join
        require(join.left_keys)
        right_columns, right_rows = load(join.source)
        if any(k not in right_columns for k in join.right_keys):
            raise ValueError("关联右表字段不存在")
        lookup = {}
        for row in right_rows:
            key = tuple(row[k] for k in join.right_keys)
            if any(value is None for value in key) or key in lookup:
                raise ValueError("关联右表键为空或重复，不满足多对一／一对一")
            lookup[key] = row
        if join.cardinality == "one_to_one":
            keys = [tuple(row[k] for k in join.left_keys) for row in rows]
            if len(set(keys)) != len(keys):
                raise ValueError("关联左表键重复，不满足一对一")
        mapping = {}
        for column in right_columns:
            if any(
                column == right_key == left_key
                for left_key, right_key in zip(join.left_keys, join.right_keys)
            ):
                continue
            new = column + "_right" if column in columns else column
            if new in columns or new in mapping.values():
                raise ValueError("关联后字段名称冲突")
            mapping[column] = new
        before, output = len(rows), []
        for row in rows:
            match = lookup.get(tuple(row[k] for k in join.left_keys))
            if match is None:
                issues.append({"row_id": row["__wb_row_id"], "reason": "join_unmatched"})
                if join.how == "inner":
                    continue
            output.append(
                {
                    **row,
                    **{new: match[old] if match else None for old, new in mapping.items()},
                    "__wb_join_row_id": match["__wb_row_id"] if match else None,
                }
            )
        rows = output
        columns.extend(mapping.values())
        steps.append({"op": "join", "before": before, "after": len(rows), "cardinality": join.cardinality})
    for op in plan.operations:
        before = len(rows)
        if op.op == "dedupe":
            require(op.keys)
            buckets = defaultdict(list)
            for i, row in enumerate(rows):
                key = tuple(row[k] for k in op.keys)
                if any(value is None for value in key):
                    raise ValueError("去重键含空值，请先明确处理规则")
                buckets[key].append(i)
            duplicate = {i for group in buckets.values() if len(group) > 1 for i in group}
            issues.extend(
                {"row_id": rows[i]["__wb_row_id"], "reason": "duplicate_candidate"} for i in sorted(duplicate)
            )
            if op.keep != "mark":
                keep = {group[0] if op.keep == "first" else group[-1] for group in buckets.values()}
                rows = [row for i, row in enumerate(rows) if i in keep]
        elif op.op == "rename":
            require([op.column])
            if op.target in columns or op.target.startswith("__wb_"):
                raise ValueError("重命名目标列冲突或使用保留前缀")
            columns = [op.target if c == op.column else c for c in columns]
            date_columns = [op.target if c == op.column else c for c in date_columns]
            for row in rows:
                row[op.target] = row.pop(op.column)
        else:
            require([op.left, op.right] if op.op == "derive" else [op.column])
            if op.op == "derive":
                if op.target in columns or op.target.startswith("__wb_"):
                    raise ValueError("派生列冲突或使用保留前缀")
                columns.append(op.target)
            output = []
            for row in rows:
                try:
                    value = row.get(op.column)
                    if op.op == "trim" and value is not None:
                        row[op.column] = str(value).strip() or None
                    elif op.op == "cast" and value is not None:
                        converted = str(value) if op.dtype == "string" else decimal(value)
                        if op.dtype == "integer":
                            if converted != converted.to_integral_value():
                                raise ValueError("整数转换不能舍弃小数")
                            converted = int(converted)
                        row[op.column] = converted
                    elif op.op == "date" and value is not None:
                        row[op.column] = datetime.strptime(str(value), op.date_format).date().isoformat()
                    elif op.op == "derive":
                        if row[op.left] is None or row[op.right] is None:
                            raise ValueError("派生计算操作数缺失")
                        left, right = decimal(row[op.left]), decimal(row[op.right])
                        if op.arithmetic == "divide" and right == 0:
                            raise ValueError("派生计算分母为0")
                        row[op.target] = {
                            "add": lambda: left + right,
                            "subtract": lambda: left - right,
                            "multiply": lambda: left * right,
                            "divide": lambda: left / right,
                        }[op.arithmetic]()
                        if op.decimals is not None:
                            row[op.target] = row[op.target].quantize(
                                Decimal(1).scaleb(-op.decimals), rounding=ROUND_HALF_UP
                            )
                        decimal(row[op.target])
                    elif op.op == "filter":
                        if op.comparison in {"is_null", "not_null"}:
                            keep = (value is None) == (op.comparison == "is_null")
                        elif value is None:
                            keep = False
                        else:
                            rhs = decimal(op.value) if isinstance(value, (Decimal, int)) else str(op.value)
                            keep = {
                                "eq": lambda: value == rhs,
                                "ne": lambda: value != rhs,
                                "gt": lambda: value > rhs,
                                "ge": lambda: value >= rhs,
                                "lt": lambda: value < rhs,
                                "le": lambda: value <= rhs,
                            }[op.comparison]()
                        if not keep:
                            continue
                    output.append(row)
                except (ValueError, TypeError, ArithmeticError) as exc:
                    if op.on_error == "fail":
                        raise ValueError(f"{op.op}失败：{exc}") from None
                    issues.append(
                        {
                            "row_id": row["__wb_row_id"],
                            "reason": f"{op.op}_quarantined",
                            "detail": str(exc)[:150],
                        }
                    )
            rows = output
            if op.op == "date":
                date_columns.append(op.column)
        if len(columns) > 100:
            raise ValueError("处理结果超过100列")
        if len(rows) * len(columns) > 500000:
            raise ValueError("处理结果超过50万单元格")
        steps.append({"op": op.op, "before": before, "after": len(rows)})
    if not rows:
        raise ValueError("清洗／筛选后没有业务数据，不生成空报表冒充成功")
    require(plan.group_by + [m.column for m in plan.metrics])
    if len({m.label for m in plan.metrics}) + len(plan.group_by) > 100:
        raise ValueError("报表列数超限")
    frame = pd.DataFrame(rows)
    groups = (
        (list(frame.groupby(plan.group_by, dropna=False, sort=True)) if plan.group_by else [((), frame)])
        if plan.metrics
        else []
    )
    if len(groups) > 200:
        raise ValueError("报表分组超过200，当前不截断结果；请缩小范围或调整分组")
    summary = []
    for key, group in groups:
        key = key if isinstance(key, tuple) else (key,)
        record = {column: normalized(value) for column, value in zip(plan.group_by, key)}
        for metric in plan.metrics:
            values = [
                value
                for value in group[metric.column].tolist()
                if value is not None and not (isinstance(value, float) and math.isnan(value))
            ]
            if (
                len(values) != len(group)
                and metric.missing_policy == "fail"
                and metric.aggregation != "count"
            ):
                raise ValueError(f"指标{metric.label}有缺失值，请明确处理或允许省略")
            numbers = [decimal(value) for value in values] if metric.aggregation != "count" else []
            if metric.rounding_policy == "reject_extra_precision" and any(
                number != number.quantize(Decimal(1).scaleb(-metric.decimals)) for number in numbers
            ):
                raise ValueError(f"指标{metric.label}源值超过声明精度，请明确允许分组舍入或提高精度")
            value = len(values) if metric.aggregation == "count" else None
            if numbers:
                value = {
                    "sum": lambda: sum(numbers, Decimal(0)),
                    "mean": lambda: sum(numbers, Decimal(0)) / len(numbers),
                    "min": lambda: min(numbers),
                    "max": lambda: max(numbers),
                }[metric.aggregation]()
                value = value.quantize(Decimal(1).scaleb(-metric.decimals), rounding=ROUND_HALF_UP)
            record[metric.label] = normalized(value)
        summary.append(record)
    controls = []
    for metric in plan.metrics:
        if metric.aggregation not in {"sum", "count"}:
            continue
        valid = [row[metric.column] for row in rows if row[metric.column] is not None]
        expected = (
            Decimal(len(valid))
            if metric.aggregation == "count"
            else sum((decimal(v) for v in valid), Decimal(0))
        )
        actual = sum(
            (Decimal(str(row[metric.label])) for row in summary if row[metric.label] is not None), Decimal(0)
        )
        reference = defaultdict(list)
        for row in rows:
            if row[metric.column] is not None:
                reference[tuple(row[k] for k in plan.group_by)].append(row[metric.column])
        rounded_reference = (
            Decimal(len(valid))
            if metric.aggregation == "count"
            else sum(
                (
                    sum((decimal(v) for v in values), Decimal(0)).quantize(
                        Decimal(1).scaleb(-metric.decimals), rounding=ROUND_HALF_UP
                    )
                    for values in reference.values()
                ),
                Decimal(0),
            )
        )
        if rounded_reference != actual:
            raise ValueError("独立总计核对失败，不发布报表")
        controls.append(
            {
                "metric": metric.label,
                "source_total": str(expected),
                "expected_group_total": str(rounded_reference),
                "group_total": str(actual),
                "rounding_delta": str(rounded_reference - expected),
                "passed": True,
            }
        )
    serialized = [{k: normalized(v) for k, v in row.items()} for row in rows]
    digest = hashlib.sha256(json.dumps(serialized, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    numeric_columns = [
        column for column in columns if any(isinstance(row.get(column), (Decimal, int)) for row in rows)
    ]
    if plan.chart != "none" and plan.metrics and len(summary) > 30:
        raise ValueError("图表分组超过30，请调整分组或明确不生成图表，当前不静默截断")
    return {
        "columns": columns,
        "rows": serialized,
        "original_rows": original_rows,
        "original_columns": original_columns,
        "report_columns": plan.group_by + [m.label for m in plan.metrics],
        "report": summary,
        "issues": issues,
        "steps": steps,
        "controls": controls,
        "input_rows": len(original_rows),
        "output_rows": len(rows),
        "source_rows_loaded": total,
        "content_hash": digest,
        "numeric_columns": numeric_columns,
        "date_columns": date_columns,
        "refresh_contract": "snapshot",
    }
