import hashlib
import json
import zipfile

import pytest
from docx import Document
from docx.enum.section import WD_SECTION_START
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from PIL import Image
from pydantic import ValidationError

from app.workbench.contracts import WordOptions
from app.workbench.runner import render
from app.workbench.word.edit import edit_word, field
from app.workbench.word.inspect import field_instructions, inspect_word


@pytest.fixture
def source(tmp_path):
    path = tmp_path / "original.docx"
    document = Document()
    document.add_paragraph("1. 项目概述")
    paragraph = document.add_paragraph()
    paragraph.add_run("Keep ").bold = True
    paragraph.add_run("old").italic = True
    paragraph.add_run(" name")
    document.add_paragraph("正文保持完整")
    document.add_table(rows=1, cols=1).cell(0, 0).text = "old table"
    document.save(path)
    return path


def test_structural_edit_keeps_source_text_runs_tables_and_updates_fields(source, tmp_path):
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    output = tmp_path / "result.docx"
    options = {
        "body_font": "宋体",
        "body_size": 12,
        "heading_font": "黑体",
        "headings": [{"paragraph_id": 0, "expected_text": "1. 项目概述", "level": 1}],
        "toc": True,
        "page_numbers": True,
        "header_text": "项目报告",
        "abstract": "所提供材料的摘要。",
    }
    log = edit_word(
        source,
        output,
        options,
        [
            {"op": "replace_text", "find": "old name", "replace": "new label"},
            {"op": "replace_text", "find": "old table", "replace": "new table"},
        ],
    )
    document = Document(output)
    assert document.paragraphs[0].style.name == "Heading 1"
    assert document.paragraphs[1].text == "Keep new label"
    assert document.paragraphs[1].runs[0].bold is True
    assert document.paragraphs[1].runs[1].italic is True
    assert document.paragraphs[1].runs[1].font.name == "宋体"
    assert document.tables[0].cell(0, 0).text == "new table"
    assert document.paragraphs[2].text == "正文保持完整"
    assert any("TOC" in instruction for instruction in field_instructions(document))
    assert "PAGE" in document.sections[0].footer._element.xml
    assert document.sections[0].header.paragraphs[0].text == "项目报告"
    assert hashlib.sha256(source.read_bytes()).hexdigest() == digest
    assert log["microsoft_word_validation"] == "unverified"


@pytest.mark.parametrize(
    "assignment",
    [
        {"paragraph_id": 999, "expected_text": "Missing", "level": 1},
        {"paragraph_id": 0, "expected_text": "Wrong", "level": 1},
    ],
)
def test_heading_requires_exact_location(source, tmp_path, assignment):
    target = tmp_path / "out.docx"
    with pytest.raises(ValueError):
        edit_word(source, target, {"headings": [assignment]})
    assert not target.exists()


@pytest.mark.parametrize(
    "edit", [{"op": "delete_all"}, {"op": "replace_text", "find": "Missing", "replace": "X"}]
)
def test_unsupported_or_unmatched_edits_fail(source, tmp_path, edit):
    with pytest.raises(ValueError):
        edit_word(source, tmp_path / "out.docx", edits=[edit])


def test_protected_tracked_or_signed_input_not_silently_modified(source, tmp_path):
    document = Document(source)
    protected = OxmlElement("w:documentProtection")
    protected.set(qn("w:enforcement"), "1")
    document.settings.element.append(protected)
    document.save(source)
    assert inspect_word(source)["editing_risks"] == ["文档保护"]
    with pytest.raises(ValueError, match="文档保护"):
        edit_word(source, tmp_path / "out.docx", {"body_size": 12})
    document.settings.element.remove(protected)
    revision = OxmlElement("w:ins")
    document.paragraphs[0]._p.append(revision)
    document.save(source)
    with pytest.raises(ValueError, match="修订"):
        edit_word(source, tmp_path / "out.docx", {"body_size": 12})


def test_images_centered_only_when_separate_from_text(tmp_path):
    image = tmp_path / "image.png"
    Image.new("RGB", (32, 32), "blue").save(image)
    source = tmp_path / "image.docx"
    document = Document()
    document.add_picture(str(image))
    paragraph = document.add_paragraph("Caption alongside ")
    paragraph.add_run().add_picture(str(image))
    document.save(source)
    log = edit_word(source, tmp_path / "result.docx", {"center_inline_images": True})
    result = Document(tmp_path / "result.docx")
    assert len(result.inline_shapes) == 2
    assert result.paragraphs[0].alignment == WD_ALIGN_PARAGRAPH.CENTER
    assert result.paragraphs[1].alignment != WD_ALIGN_PARAGRAPH.CENTER
    assert any("混排" in warning for warning in log["warnings"])


def test_signed_package_and_duplicate_zip_entries_rejected(source, tmp_path):
    with zipfile.ZipFile(source, "a") as archive:
        archive.writestr("_xmlsignatures/sig1.xml", "<signature/>")
    with pytest.raises(ValueError, match="数字签名"):
        edit_word(source, tmp_path / "out.docx", {"body_size": 12})
    duplicate = tmp_path / "duplicate.docx"
    with zipfile.ZipFile(duplicate, "w") as archive:
        archive.writestr("same", "A")
        with pytest.warns(UserWarning):
            archive.writestr("same", "B")
    from app.workbench.runner import check_package

    with pytest.raises(ValueError, match="重复"):
        check_package(duplicate)


def test_external_resources_are_not_loaded_for_editing(source, tmp_path):
    document = Document(source)
    document.part.relate_to(
        "https://example.com/image.png",
        "http://schemas.openxmlformats.org/officeDocument/2006/relationships/image",
        is_external=True,
    )
    document.save(source)
    with pytest.raises(ValueError, match="外部资源"):
        edit_word(source, tmp_path / "out.docx", {"body_size": 12})


def test_existing_toc_rejected_and_own_toc_is_idempotent(source, tmp_path):
    document = Document(source)
    document.paragraphs[0].style = "Heading 1"
    document.save(source)
    first, second = tmp_path / "one.docx", tmp_path / "two.docx"
    edit_word(source, first, {"toc": True, "page_numbers": True, "abstract": "Test"})
    edit_word(first, second, {"toc": True, "page_numbers": True, "abstract": "Revised"})
    result = Document(second)
    assert sum("TOC" in text for text in field_instructions(result)) == 1
    assert result.element.xml.count('w:val="workbench-abstract"') == 1
    assert result.sections[0].footer._element.xml.count(" PAGE ") == 1
    document = Document(source)
    field(document.add_paragraph(), ' TOC \\o "1-3" ', "Old directory")
    document.save(source)
    with pytest.raises(ValueError, match="已有目录"):
        edit_word(source, tmp_path / "out.docx", {"toc": True})


def test_sections_page_restart_requires_explicit_valid_section(source, tmp_path):
    document = Document(source)
    document.add_section(WD_SECTION_START.NEW_PAGE)
    document.save(source)
    with pytest.raises(ValueError, match="明确"):
        edit_word(source, tmp_path / "out.docx", {"page_numbers": True, "page_start": 1})
    with pytest.raises(ValueError, match="不存在"):
        edit_word(
            source, tmp_path / "out.docx", {"page_numbers": True, "page_start": 1, "page_start_section": 9}
        )
    target = tmp_path / "result.docx"
    edit_word(source, target, {"page_numbers": True, "page_start": 1, "page_start_section": 1})
    result = Document(target)
    assert len(result.sections) == 2
    assert result.sections[1]._sectPr.find(qn("w:pgNumType")).get(qn("w:start")) == "1"


def test_header_footer_conflicts_are_not_overwritten(source, tmp_path):
    document = Document(source)
    document.sections[0].header.paragraphs[0].text = "Existing header"
    document.sections[0].footer.paragraphs[0].text = "Confidential"
    document.save(source)
    with pytest.raises(ValueError, match="页眉"):
        edit_word(source, tmp_path / "out.docx", {"header_text": "New header"})
    with pytest.raises(ValueError, match="页脚"):
        edit_word(source, tmp_path / "out.docx", {"page_numbers": True})


def test_original_path_and_possible_static_toc_are_not_overwritten(source, tmp_path):
    with pytest.raises(ValueError, match="覆盖"):
        edit_word(source, source, {"body_size": 12})
    document = Document(source)
    document.add_paragraph("目录")
    document.save(source)
    with pytest.raises(ValueError, match="静态目录"):
        edit_word(source, tmp_path / "out.docx", {"toc": True})


def test_word_tool_validation_no_fake_output_without_source(source, tmp_path, monkeypatch):
    with pytest.raises(ValidationError):
        WordOptions.model_validate({"heading_sizes": [10, -1, 999]})
    with pytest.raises(ValueError, match="目标docx"):
        render({"title": "Test", "summary": "", "word": {"toc": True}}, ["docx"], tmp_path, [])
    monkeypatch.setattr("app.workbench.word.update.shutil.which", lambda _: None)
    plan = {"title": "Test", "summary": "", "word": {"page_numbers": True}}
    result = render(plan, ["docx"], tmp_path, [str(source)])
    assert "word-edit-log.json" in result["files"]
    assert result["validation"]["document.docx"]["fields"] == "pending_update"
    assert (
        json.loads((tmp_path / "word-edit-log.json").read_text(encoding="utf-8"))["fields"]
        == "pending_update"
    )
