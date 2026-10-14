from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Source(Strict):
    index: int = Field(ge=0, le=4)
    sheet: str | None = Field(default=None, max_length=100)
    header_row: int = Field(default=1, ge=1, le=50)
    include_hidden: bool = False
    encoding: Literal["utf-8-sig", "gb18030"] = "utf-8-sig"


class Operation(Strict):
    op: Literal["trim", "rename", "cast", "date", "dedupe", "filter", "derive"]
    column: str | None = Field(default=None, max_length=100)
    target: str | None = Field(default=None, max_length=100)
    dtype: Literal["string", "decimal", "integer"] | None = None
    date_format: str | None = Field(default=None, max_length=50)
    keys: list[str] = Field(default_factory=list, max_length=5)
    keep: Literal["first", "last", "mark"] = "mark"
    comparison: Literal["eq", "ne", "gt", "ge", "lt", "le", "is_null", "not_null"] = "eq"
    value: str | int | float | None = None
    arithmetic: Literal["add", "subtract", "multiply", "divide"] | None = None
    left: str | None = None
    right: str | None = None
    on_error: Literal["fail", "quarantine"] = "fail"
    decimals: int | None = Field(default=None, ge=0, le=6)

    @model_validator(mode="after")
    def required_args(self):
        if self.op == "dedupe" and not self.keys:
            raise ValueError("去重必须指定业务键")
        if self.op == "derive":
            if not all((self.target, self.left, self.right, self.arithmetic)):
                raise ValueError("派生计算必须明确左右列、运算及目标列")
        elif self.op != "dedupe" and not self.column:
            raise ValueError("操作必须指定列")
        if self.op == "cast" and not self.dtype:
            raise ValueError("类型转换必须明确目标类型")
        if self.op == "date" and not self.date_format:
            raise ValueError("日期转换必须明确格式，不自动猜测日月顺序")
        if self.op == "date" and "%y" in self.date_format:
            raise ValueError("两位年份需要先明确世纪，请提供四位年份格式")
        if self.op == "date":
            aliases = {"YYYY-MM-DD": "%Y-%m-%d", "YYYY/MM/DD": "%Y/%m/%d", "DD/MM/YYYY": "%d/%m/%Y", "MM/DD/YYYY": "%m/%d/%Y", "DD-MM-YYYY": "%d-%m-%Y", "YYYYMMDD": "%Y%m%d"}
            selected = self.date_format.strip()
            self.date_format = aliases.get(selected.upper(), selected)
            if self.date_format not in set(aliases.values()):
                raise ValueError("日期格式不受支持，请明确四位年、月、日顺序；不猜测未知格式")
        if self.op == "filter" and self.comparison not in {"is_null", "not_null"} and self.value is None:
            raise ValueError("空值筛选请使用is_null／not_null")
        if self.op == "rename" and not self.target:
            raise ValueError("重命名必须指定新列名")
        return self


class Join(Strict):
    source: Source
    left_keys: list[str] = Field(min_length=1, max_length=5)
    right_keys: list[str] = Field(min_length=1, max_length=5)
    how: Literal["left", "inner"] = "left"
    cardinality: Literal["one_to_one", "many_to_one"] = "many_to_one"

    @model_validator(mode="after")
    def sizes(self):
        if len(self.left_keys) != len(self.right_keys):
            raise ValueError("关联键数量不一致")
        return self


class Metric(Strict):
    column: str = Field(min_length=1, max_length=100)
    aggregation: Literal["sum", "mean", "count", "min", "max"] = "sum"
    label: str = Field(min_length=1, max_length=100)
    decimals: int = Field(default=2, ge=0, le=6)
    missing_policy: Literal["fail", "omit"] = "fail"
    rounding_policy: Literal["reject_extra_precision", "group_round"] = "reject_extra_precision"


class DataPlan(Strict):
    schema_version: Literal[1] = 1
    title: str = Field(min_length=1, max_length=150)
    sources: list[Source] = Field(min_length=1, max_length=5)
    join: Join | None = None
    operations: list[Operation] = Field(default_factory=list, max_length=25)
    group_by: list[str] = Field(default_factory=list, max_length=3)
    metrics: list[Metric] = Field(default_factory=list, max_length=5)
    chart: Literal["bar", "line", "scatter", "none"] = "bar"
    chart_metric: str | None = Field(default=None, max_length=100)
    assumptions: list[str] = Field(default_factory=list, max_length=20)
    questions: list[str] = Field(default_factory=list, max_length=5)
    refresh_contract: Literal["snapshot"] = "snapshot"

    @model_validator(mode="after")
    def labels(self):
        if len({m.label for m in self.metrics}) != len(self.metrics):
            raise ValueError("指标名称不能重复")
        if set(self.group_by) & {m.label for m in self.metrics}:
            raise ValueError("指标名称不能与分组字段重复")
        if self.group_by and not self.metrics:
            raise ValueError("分组报表必须明确指标")
        if self.chart != "none" and len(self.metrics) > 1 and self.chart_metric is None:
            raise ValueError("多个指标时必须明确图表指标，避免混合单位")
        if self.chart_metric is not None and self.chart_metric not in {m.label for m in self.metrics}:
            raise ValueError("图表指标不存在")
        return self
