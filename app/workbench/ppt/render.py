import hashlib
import json
import math
import unicodedata
import zipfile
from pathlib import Path
from xml.etree import ElementTree

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE
from pptx.enum.shapes import MSO_SHAPE, MSO_SHAPE_TYPE
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Inches, Pt

from app.workbench.contracts import PptOptions, Slide

THEMES = {
    "emerald": {"background": "F3F8F5", "text": "18372E", "accent": "176B53", "muted": "60796E"},
    "slate": {"background": "F5F7FB", "text": "1B2C43", "accent": "285F91", "muted": "60758C"},
    "night": {"background": "12271F", "text": "EFFBF5", "accent": "63D5AC", "muted": "A3C6B5"},
}


def font_run(run, options, size, color):
    run.font.name = options.font
    run.font.size = Pt(size)
    if color is not None:
        run.font.color.rgb = RGBColor.from_string(color)
    properties = run._r.get_or_add_rPr()
    asian = properties.find("{http://schemas.openxmlformats.org/drawingml/2006/main}ea")
    if asian is None:
        asian = OxmlElement("a:ea")
        properties.append(asian)
    asian.set("typeface", options.font)


def units(text):
    return sum(1 if unicodedata.east_asian_width(char) in {"W", "F"} else 0.58 for char in text)


def lines(text, width, size):
    # Conservative supported-template capacity check, not a font-renderer proof.
    return sum(max(1, math.ceil(units(part) * size / (width * 72))) for part in text.splitlines() or [""])


def textbox(slide, name, text, rect, options, size, color, bold=False):
    x, y, width, height = rect
    if lines(text, width - 0.16, size) * size * 1.3 > height * 72:
        raise ValueError(f"PPT文字超出版式容量：{name}，请缩短或拆页；不会截断或缩至不可读字号")
    shape = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(width), Inches(height))
    shape.name = name
    frame = shape.text_frame
    frame.word_wrap = True
    frame.margin_left = frame.margin_right = Inches(0.08)
    frame.margin_top = frame.margin_bottom = 0
    for index, value in enumerate(text.splitlines() or [""]):
        paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        run = paragraph.add_run()
        run.text = value
        run.font.bold = bold
        font_run(run, options, size, color)
    return shape


def body(slide, name, bullets, rect, options, palette):
    x, y, width, height = rect
    texts = ["• " + value for value in bullets]
    required = sum(lines(value, width - 0.18, options.body_size) * options.body_size * 1.35 + 10 for value in texts)
    if required > height * 72:
        raise ValueError(f"PPT要点超出版式容量：{name}，请减少每页文字或拆页")
    shape = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(width), Inches(height))
    shape.name = name
    frame = shape.text_frame
    frame.word_wrap = True
    frame.margin_left = frame.margin_right = Inches(0.08)
    frame.margin_top = frame.margin_bottom = 0
    for index, value in enumerate(texts):
        paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        paragraph.space_after = Pt(10)
        paragraph.line_spacing = 1.3
        run = paragraph.add_run()
        run.text = value
        font_run(run, options, options.body_size, palette["text"])


def preflight(path):
    from app.workbench.runner import check_package
    check_package(path)
    with zipfile.ZipFile(path) as archive:
        for name in archive.namelist():
            lower = name.lower()
            if lower.startswith("_xmlsignatures/") or (lower.startswith("ppt/media/") and lower.endswith((".mp4", ".wmv", ".mp3", ".wav"))):
                raise ValueError("PPT签名或音视频内容不属于当前安全编辑范围")
            if lower.endswith(".rels"):
                for relation in ElementTree.fromstring(archive.read(name)):
                    if relation.get("TargetMode") == "External":
                        raise ValueError("PPT含外部资源或外部链接，当前不自动编辑")
            if (lower.startswith("ppt/slides/slide") or lower == "ppt/presentation.xml") and lower.endswith(".xml"):
                for node in ElementTree.fromstring(archive.read(name)).iter():
                    if node.tag.rsplit("}", 1)[-1] in {"timing", "oleObj", "videoFile", "audioFile", "modifyVerifier"}:
                        raise ValueError("PPT含保护、动画、OLE或媒体对象，当前不自动编辑")
    deck = Presentation(path)
    if not 0 < len(deck.slides) <= 50:
        raise ValueError("PPT编辑当前支持1至50页")
    if sum(len(slide.shapes) for slide in deck.slides) > 1000:
        raise ValueError("PPT对象超过1000个，请缩小范围")
    for slide in deck.slides:
        for shape in slide.shapes:
            if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
                raise ValueError("PPT分组对象需单独验收，当前不自动编辑")
            if shape.shape_type == MSO_SHAPE_TYPE.DIAGRAM:
                raise ValueError("PPT SmartArt不属于当前安全编辑范围")
    return deck


def signature(deck):
    return [{"id": slide.slide_id, "shapes": [{"id": shape.shape_id, "name": shape.name, "type": int(shape.shape_type),
            "text": shape.text if shape.has_text_frame else None,
            "table": [[cell.text for cell in row.cells] for row in shape.table.rows] if shape.has_table else None,
            "image_hash": hashlib.sha256(shape.image.blob).hexdigest() if shape.shape_type == MSO_SHAPE_TYPE.PICTURE else None}
           for shape in slide.shapes]} for slide in deck.slides]


def footer(slide, options, palette, index, total, width=13.333, height=7.5):
    if width < 4 or height < 3:
        raise ValueError("PPT页面过小，不能安全添加页脚")
    if options.footer_text:
        textbox(slide, "WB:footer", options.footer_text, (0.5, height - 0.42, width - 2, 0.25), options, 10, palette["muted"])
    if options.page_numbers:
        textbox(slide, "WB:page", f"{index} / {total}", (width - 1.25, height - 0.42, 0.8, 0.25), options, 10, palette["muted"])


def add_analysis_chart(slide, analysis, options, palette):
    configuration = analysis["plan"]
    rows = analysis["table"]
    dimensions = configuration.get("group_by", [])
    metric = configuration.get("value")
    if configuration.get("chart") not in {"bar", "line"} or not dimensions or metric not in analysis["columns"]:
        raise ValueError("PPT原生图表首版需要实际分组结果及明确bar/line数值指标")
    if not rows or len(rows) > 30:
        raise ValueError("PPT原生图表支持1至30组，不静默截断")
    values = [float(row[metric]) for row in rows]
    if any(not math.isfinite(value) or abs(value) > 1e12 for value in values):
        raise ValueError("PPT图表数值超出当前有限范围")
    data = CategoryChartData()
    def safe_label(value):
        value = str(value)
        return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) else value
    data.categories = [safe_label(" / ".join(str(row[column]) for column in dimensions)) for row in rows]
    data.add_series(safe_label(metric), values)
    chart_type = XL_CHART_TYPE.LINE if configuration["chart"] == "line" else XL_CHART_TYPE.COLUMN_CLUSTERED
    shape = slide.shapes.add_chart(chart_type, Inches(0.9), Inches(2.0), Inches(11.5), Inches(4.6), data)
    shape.name = "WB:native-chart"
    chart = shape.chart
    chart.has_legend = False
    chart.category_axis.tick_labels.font.name = options.font
    chart.category_axis.tick_labels.font.size = Pt(14)
    chart.value_axis.tick_labels.font.name = options.font
    chart.value_axis.tick_labels.font.size = Pt(14)
    chart.plots[0].series[0].format.line.color.rgb = RGBColor.from_string(palette["accent"])
    if configuration["chart"] == "bar":
        chart.plots[0].series[0].format.fill.solid()
        chart.plots[0].series[0].format.fill.fore_color.rgb = RGBColor.from_string(palette["accent"])


def create(plan, options, output):
    palette = THEMES[options.theme]
    deck = Presentation()
    deck.slide_width, deck.slide_height = Inches(13.333), Inches(7.5)
    items = [Slide.model_validate(item) for item in plan.get("slides", [])]
    if not items:
        items = [Slide(title=plan["title"], bullets=[plan["summary"]], layout="cover")]
    has_analysis = plan.get("verified_analysis") is not None
    if has_analysis and not any(item.layout == "chart" for item in items):
        items.append(Slide(title="实际数据分析结果", bullets=[], layout="chart"))
    if len(items) > 20:
        raise ValueError("PPT制作最多20页")
    for index, item in enumerate(items, 1):
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        background = slide.background.fill
        background.solid()
        background.fore_color.rgb = RGBColor.from_string(palette["background"])
        accent = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, Inches(0.18), deck.slide_height)
        accent.name = "WB:accent"
        accent.fill.solid()
        accent.fill.fore_color.rgb = RGBColor.from_string(palette["accent"])
        accent.line.fill.background()
        if item.layout in {"cover", "section"}:
            textbox(slide, "WB:title", item.title, (0.8, 1.55, 11.6, 1.7), options, options.title_size + 4, palette["text"], True)
            body(slide, "WB:body", item.bullets, (0.85, 3.4, 11.3, 2.8), options, palette)
        else:
            textbox(slide, "WB:title", item.title, (0.7, 0.55, 11.9, 1.2), options, options.title_size, palette["text"], True)
            if item.layout == "chart":
                if not has_analysis:
                    raise ValueError("PPT图表页缺少实际工具计算结果，不采用模型编造的数据")
                analysis = plan["verified_analysis"]
                if analysis["plan"].get("chart") in {"bar", "line"}:
                    add_analysis_chart(slide, analysis, options, palette)
                elif (output / "chart.png").exists():
                    textbox(slide, "WB:image-chart-note", "图表图片（非原生，可编辑数据另见分析成果）", (0.8, 1.8, 11.7, 0.4), options, 14, palette["muted"])
                    slide.shapes.add_picture(str(output / "chart.png"), Inches(1), Inches(2.3), width=Inches(10.8))
                else:
                    raise ValueError("缺少受支持的图表结果，不生成空图")
            elif item.layout == "two_column":
                split = (len(item.bullets) + 1) // 2
                body(slide, "WB:body:left", item.bullets[:split], (0.8, 2.05, 5.7, 4.6), options, palette)
                body(slide, "WB:body:right", item.bullets[split:], (6.9, 2.05, 5.6, 4.6), options, palette)
            else:
                body(slide, "WB:body", item.bullets, (0.8, 2.05, 11.7, 4.6), options, palette)
        if item.notes:
            slide.notes_slide.notes_text_frame.text = item.notes
        footer(slide, options, palette, index, len(items))
    return deck


def edit(source, options, edits):
    deck = preflight(source)
    before = signature(deck)
    replacements = []
    for operation in edits:
        if operation.get("op") != "replace_text" or not isinstance(operation.get("find"), str) or not operation["find"]:
            raise ValueError("PPT编辑仅支持明确replace_text；未知操作不忽略")
        found = False
        for slide in deck.slides:
            for shape in slide.shapes:
                frames = [(shape.text_frame, shape.width / Inches(1), shape.height / Pt(1), False)] if shape.has_text_frame else []
                if shape.has_table:
                    frames += [(cell.text_frame, shape.table.columns[col].width / Inches(1), row.height / Pt(1), True)
                               for row in shape.table.rows for col, cell in enumerate(row.cells) if not cell.is_spanned]
                for frame, frame_width, frame_height, is_table in frames:
                    for paragraph in frame.paragraphs:
                        if operation["find"] not in paragraph.text:
                            continue
                        if not any(operation["find"] in run.text for run in paragraph.runs):
                            raise ValueError("PPT替换跨越多个样式run，当前拒绝以保护格式")
                        for run in paragraph.runs:
                            if operation["find"] in run.text:
                                run.text = run.text.replace(operation["find"], str(operation.get("replace", "")))
                                found = True
        if not found:
            raise ValueError("PPT替换原文未匹配，不伪装修改成功")
        replacements.append(operation)
    if options:
        for index, slide in enumerate(deck.slides, 1):
            if any(shape.name.startswith("WB:footer") or shape.name.startswith("WB:page") for shape in slide.shapes):
                if options.footer_text or options.page_numbers:
                    raise ValueError("PPT已有工具页脚/页码，当前不覆盖；请关闭新页脚与页码或使用原文替换")
            for shape in slide.shapes:
                frames = [(shape.text_frame, shape.width / Inches(1), shape.height / Pt(1), False)] if shape.has_text_frame else []
                if shape.has_table:
                    frames += [(cell.text_frame, shape.table.columns[col].width / Inches(1), row.height / Pt(1), True)
                               for row in shape.table.rows for col, cell in enumerate(row.cells) if not cell.is_spanned]
                for frame, frame_width, frame_height, is_table in frames:
                    is_title = shape.name == "WB:title" or (slide.shapes.title is not None and shape.shape_id == slide.shapes.title.shape_id)
                    is_footer = shape.name in {"WB:footer", "WB:page"}
                    size = options.table_size if is_table else options.title_size if is_title else options.body_size
                    if not is_footer:
                        width = max(0.1, frame_width - 0.16)
                        height = frame_height
                        if sum(lines(p.text, width, size) * size * 1.3 for p in frame.paragraphs) > height:
                            raise ValueError("现有PPT文字在新字号下可能溢出，请降低字号或先调整文本框布局")
                    for paragraph in frame.paragraphs:
                        for run in paragraph.runs:
                            # Existing geometry/background/semantic emphasis remain untouched.
                            font_run(run, options, (run.font.size / Pt(1) if run.font.size else 10) if is_footer else size, None)
            if options.footer_text or options.page_numbers:
                raise ValueError("已有PPT页脚/页码需预留安全区，当前只支持生成文稿添加；源稿整理请关闭该两项")
    return deck, before, replacements


def render_ppt(plan, sources, output):
    candidates = [Path(p) for p in sources if Path(p).suffix.lower() == ".pptx"]
    if len(candidates) > 1:
        raise ValueError("PPT编辑请只选择一个目标pptx")
    source = candidates[0] if candidates else None
    options = PptOptions.model_validate(plan["ppt"]) if plan.get("ppt") else None
    before, replacements = [], []
    if source:
        if not options and not plan.get("edits"):
            raise ValueError("已有PPT需要明确样式或文字修改方案，不追加另一份文稿")
        deck, before, replacements = edit(source, options, plan.get("edits", []))
    else:
        if plan.get("edits"):
            raise ValueError("PPT文字编辑需要来源pptx")
        deck = create(plan, options or PptOptions(), output)
    destination = output / "presentation.pptx"
    expected = signature(deck)
    deck.save(destination)
    reopened = Presentation(destination)
    after = signature(reopened)
    if expected != after:
        raise ValueError("PPT保存重开后的文字/表格/图片或对象清单不一致")
    if source:
        for original, current in zip(before, after, strict=True):
            for old_shape, new_shape in zip(original["shapes"], current["shapes"], strict=True):
                if old_shape["id"] != new_shape["id"] or old_shape["type"] != new_shape["type"] or old_shape["image_hash"] != new_shape["image_hash"]:
                    raise ValueError("PPT对象保留检查失败")
    log = {"source_sha256": hashlib.sha256(source.read_bytes()).hexdigest() if source else None,
           "output_sha256": hashlib.sha256(destination.read_bytes()).hexdigest(), "mode": "edit" if source else "create",
           "options": options.model_dump() if options else PptOptions().model_dump() if not source else None,
           "slides": len(reopened.slides), "before": before, "after": after, "replacements": replacements,
           "page_number_contract": "generated_snapshot", "validation": {"structure": "passed", "wps": "not_run", "microsoft_office": "not_run", "acceptance": "awaiting_compatibility"}}
    if plan.get("verified_analysis"):
        log["analysis_hash"] = hashlib.sha256(json.dumps(plan["verified_analysis"], sort_keys=True, ensure_ascii=False, allow_nan=False).encode()).hexdigest()
        log["chart_contract"] = "native" if plan["verified_analysis"]["plan"].get("chart") in {"bar", "line"} else "image_not_native"
        log["chart_label_policy"] = "Formula-like category/series strings are prefixed for workbook safety; machine analysis keeps original values."
    (output / "ppt-edit-log.json").write_text(json.dumps(log, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"files": ["presentation.pptx", "ppt-edit-log.json"], "validation": log["validation"],
            "warnings": ["PPT已生成原生可编辑文字和样式；字体替代、溢出及WPS/Microsoft最终版式需实测。", "已有文稿保留背景与位置；复杂动画、SmartArt、分组、外链和嵌入对象当前不编辑。"] if source else ["PPT使用受控内置主题；页码为生成时快照，重排后请重新生成或手工更新。WPS/Microsoft兼容及字体替代需实测。"]}
