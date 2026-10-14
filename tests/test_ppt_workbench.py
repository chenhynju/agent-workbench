import hashlib
import json
from io import BytesIO
from zipfile import ZipFile

import pytest
from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Inches

from app.workbench.contracts import WorkPlan
from app.workbench.ppt.render import render_ppt


def test_native_layouts_notes_page_numbers_and_themes(tmp_path):
    plan = {"title": "合成汇报", "summary": "测试", "ppt": {"theme": "night", "footer_text": "合成数据"}, "slides": [
        {"title": "项目交付", "bullets": ["已完成三个里程碑"], "layout": "cover", "notes": "仅合成材料"},
        {"title": "下一步", "bullets": ["接口", "测试", "文档", "复核"], "layout": "two_column"},
    ]}
    result = render_ppt(plan, [], tmp_path)
    deck = Presentation(tmp_path / "presentation.pptx")
    assert len(deck.slides) == 2
    assert deck.slide_width / Inches(1) == pytest.approx(13.333)
    assert deck.slides[0].background.fill.fore_color.rgb == RGBColor.from_string("12271F")
    assert "仅合成材料" in deck.slides[0].notes_slide.notes_text_frame.text
    assert any(shape.text == "2 / 2" for shape in deck.slides[1].shapes if shape.has_text_frame)
    assert result["validation"]["acceptance"] == "awaiting_compatibility"


def test_native_chart_uses_verified_values_and_safe_labels(tmp_path):
    plan = {"title": "指标", "summary": "合成数据", "slides": [{"title": "销售额", "bullets": [], "layout": "chart"}],
            "verified_analysis": {"plan": {"group_by": ["region"], "value": "amount", "chart": "bar"},
                                  "columns": ["region", "amount"], "table": [{"region": "=1+1", "amount": 30.15}, {"region": "B", "amount": 8.75}]}}
    render_ppt(plan, [], tmp_path)
    deck = Presentation(tmp_path / "presentation.pptx")
    chart = next(shape.chart for shape in deck.slides[0].shapes if shape.has_chart)
    assert chart.series[0].values == (30.15, 8.75)
    import openpyxl
    with ZipFile(tmp_path / "presentation.pptx") as archive:
        embedded = next(name for name in archive.namelist() if name.startswith("ppt/embeddings/"))
        book = openpyxl.load_workbook(BytesIO(archive.read(embedded)))
        assert book.active["A2"].data_type == "s"
        assert book.active["A2"].value == "'=1+1"
        book.close()


def test_edit_preserves_slide_image_table_background_and_emphasis(tmp_path):
    source = tmp_path / "source.pptx"
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[1])
    slide.shapes.title.text = "Old title"
    frame = slide.placeholders[1].text_frame
    frame.text = "Keep body"
    frame.paragraphs[0].runs[0].font.bold = True
    picture = tmp_path / "picture.png"
    Image.new("RGB", (80, 40), "blue").save(picture)
    slide.shapes.add_picture(str(picture), Inches(6), Inches(1), width=Inches(1))
    table = slide.shapes.add_table(1, 2, Inches(1), Inches(5), Inches(4), Inches(0.5)).table
    table.cell(0, 0).text, table.cell(0, 1).text = "Item", "10.05"
    deck.save(source)
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    result = render_ppt({"title": "Style", "summary": "", "ppt": {"font": "Arial", "page_numbers": False},
                         "edits": [{"op": "replace_text", "find": "Old title", "replace": "New title"}]}, [source], tmp_path)
    revised = Presentation(tmp_path / "presentation.pptx")
    assert len(revised.slides) == 1
    assert len(revised.slides[0].shapes) == len(slide.shapes)
    assert revised.slides[0].shapes.title.text == "New title"
    assert revised.slides[0].placeholders[1].text_frame.paragraphs[0].runs[0].font.bold
    assert hashlib.sha256(source.read_bytes()).hexdigest() == digest
    log = json.loads((tmp_path / "ppt-edit-log.json").read_text(encoding="utf-8"))
    assert log["mode"] == "edit" and result["validation"]["wps"] == "not_run"


def test_long_content_missing_data_and_unknown_operations_rejected(tmp_path):
    with pytest.raises(ValueError, match="容量"):
        render_ppt({"title": "Long", "summary": "", "slides": [{"title": "Title", "bullets": ["长" * 3000]}]}, [], tmp_path)
    with pytest.raises(ValueError, match="实际工具"):
        render_ppt({"title": "Fake", "summary": "", "slides": [{"title": "Chart", "bullets": [], "layout": "chart"}]}, [], tmp_path)
    source = tmp_path / "source.pptx"
    deck = Presentation()
    deck.slides.add_slide(deck.slide_layouts[1]).shapes.title.text = "Keep"
    deck.save(source)
    with pytest.raises(ValueError, match="明确样式"):
        render_ppt({"title": "Edit", "summary": ""}, [source], tmp_path)
    with pytest.raises(ValueError, match="未知操作"):
        render_ppt({"title": "Edit", "summary": "", "edits": [{"op": "delete_slide"}]}, [source], tmp_path)


def test_external_link_and_cross_run_replacement_rejected(tmp_path):
    source = tmp_path / "source.pptx"
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[1])
    paragraph = slide.shapes.title.text_frame.paragraphs[0]
    paragraph.add_run().text = "Old "
    paragraph.add_run().text = "title"
    deck.save(source)
    with pytest.raises(ValueError, match="多个样式"):
        render_ppt({"title": "Edit", "summary": "", "edits": [{"op": "replace_text", "find": "Old title", "replace": "New"}]}, [source], tmp_path)
    paragraph.runs[0].hyperlink.address = "https://example.com"
    deck.save(source)
    with pytest.raises(ValueError, match="外部"):
        render_ppt({"title": "Edit", "summary": "", "ppt": {"page_numbers": False}}, [source], tmp_path)


def test_real_model_type_alias_is_validated_and_unknown_edit_stays_blocked():
    plan = WorkPlan.model_validate({"title": "Edit", "summary": "", "edits": [{"type": "replace_text", "find": "Old", "replace": "New"}]})
    assert plan.model_dump()["edits"] == [{"op": "replace_text", "find": "Old", "replace": "New"}]
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        WorkPlan.model_validate({"title": "Edit", "summary": "", "edits": [{"type": "delete_slide", "find": "Old", "replace": "New"}]})
    with pytest.raises(ValidationError):
        WorkPlan.model_validate({"title": "Edit", "summary": "", "edits": [{"op": "replace_text", "find": "Old", "replace": "New", "type": "delete_slide"}]})
