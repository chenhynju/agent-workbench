from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class TaskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    goal: str = Field(min_length=3, max_length=6000)
    kind: Literal["office", "analysis", "pdf", "minutes", "vba"] = "office"
    assets: list[str] = Field(default_factory=list, max_length=5)
    outputs: list[Literal["docx", "xlsx", "pptx", "charts", "markdown", "vba", "ics"]] = Field(
        default_factory=lambda: ["docx"], max_length=7
    )
    context: str = Field(default="", max_length=30000)
    parent_id: str | None = None
    timezone: str = "Asia/Shanghai"
    provider: Literal["default", "deepseek", "qwen", "chatglm", "custom"] | None = None


class AssetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=200)
    content: str = Field(max_length=14_000_000)


class Section(BaseModel):
    title: str
    body: str


class Slide(BaseModel):
    title: str = Field(max_length=150)
    bullets: list[str] = Field(max_length=8)
    layout: Literal["cover", "section", "bullets", "two_column", "summary", "chart"] = "bullets"
    notes: str = Field(default="", max_length=4000)


class PptOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")
    theme: Literal["emerald", "slate", "night"] = "emerald"
    font: str = Field(default="Microsoft YaHei", min_length=1, max_length=80)
    title_size: int = Field(default=32, ge=24, le=40)
    body_size: int = Field(default=20, ge=16, le=26)
    table_size: int = Field(default=12, ge=10, le=20)
    footer_text: str = Field(default="", max_length=80)
    page_numbers: bool = True


class HeadingAssignment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    paragraph_id: int = Field(ge=0, le=9999)
    expected_text: str = Field(min_length=1, max_length=1000)
    level: int = Field(ge=1, le=3)


class WordOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")
    body_font: str | None = Field(default=None, min_length=1, max_length=80)
    body_size: float | None = Field(default=None, ge=6, le=48)
    heading_font: str | None = Field(default=None, min_length=1, max_length=80)
    heading_sizes: list[Annotated[float, Field(ge=6, le=72)]] | None = Field(
        default=None, min_length=3, max_length=3
    )
    line_spacing: float | None = Field(default=None, ge=1, le=3)
    paragraph_spacing: float | None = Field(default=None, ge=0, le=36)
    headings: list[HeadingAssignment] = Field(default_factory=list, max_length=150)
    center_inline_images: bool = False
    header_text: str | None = Field(default=None, max_length=200)
    page_numbers: bool = False
    page_start: int | None = Field(default=None, ge=1, le=10000)
    page_start_section: int | None = Field(default=None, ge=0, le=100)
    different_first_page: bool | None = None
    toc: bool = False
    toc_levels: int = Field(default=3, ge=1, le=3)
    abstract: str | None = Field(default=None, min_length=1, max_length=6000)


class AnalysisPlan(BaseModel):
    dataset: int = Field(default=0, ge=0, le=4)
    group_by: list[str] = Field(default_factory=list, max_length=3)
    value: str | None = None
    aggregation: Literal["sum", "mean", "median", "count", "min", "max", "std"] = "sum"
    filters: list[dict] = Field(default_factory=list, max_length=10)
    sort_by: str | None = None
    ascending: bool = False
    limit: int = Field(default=30, ge=1, le=200)
    chart: Literal["bar", "line", "scatter", "hist", "box", "heatmap"] = "bar"
    x: str | None = None
    y: str | None = None
    title: str = "数据分析"
    time_column: str | None = None
    time_period: Literal["day", "week", "month", "year"] = "month"


class ReplaceTextEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    op: Literal["replace_text"]
    find: str = Field(min_length=1, max_length=4000)
    replace: str = Field(max_length=6000)


class SetCellEdit(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    op: Literal["set_cell"]
    sheet: str | None = Field(default=None, max_length=31)
    cell: str = Field(pattern=r"^[A-Z]{1,3}[1-9][0-9]{0,5}$")
    value: str | int | float | bool | None


class SetFormulaEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    op: Literal["set_formula"]
    sheet: str | None = Field(default=None, max_length=31)
    cell: str = Field(pattern=r"^[A-Z]{1,3}[1-9][0-9]{0,5}$")
    value: str = Field(min_length=2, max_length=4000)


class WorkPlan(BaseModel):
    title: str = Field(max_length=200)
    summary: str = Field(max_length=10000)
    sections: list[Section] = Field(default_factory=list, max_length=30)
    slides: list[Slide] = Field(default_factory=list, max_length=20)
    sheets: list[dict] = Field(default_factory=list, max_length=8)
    analysis: AnalysisPlan | None = None
    vba: str = Field(default="", max_length=60000)
    vba_instructions: str = Field(default="", max_length=10000)
    meeting: dict | None = None
    warnings: list[str] = Field(default_factory=list, max_length=30)
    questions: list[str] = Field(default_factory=list, max_length=5)
    edits: list[Annotated[ReplaceTextEdit | SetCellEdit | SetFormulaEdit, Field(discriminator="op")]] = Field(default_factory=list, max_length=100)
    word: WordOptions | None = None
    ppt: PptOptions | None = None

    @model_validator(mode="before")
    @classmethod
    def normalize_legacy_edit_key(cls, value):
        if isinstance(value, dict) and isinstance(value.get("edits"), list):
            edits = []
            for edit in value["edits"]:
                if isinstance(edit, dict) and "op" not in edit and "type" in edit:
                    edit = {**edit, "op": edit["type"]}
                    edit.pop("type")
                edits.append(edit)
            return {**value, "edits": edits}
        return value
