"""Build simple editable DOCX templates with the bundled artifact Python runtime."""

import json
from pathlib import Path

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

root = Path(__file__).resolve().parents[1]
output = root / "templates/office-starter/v1"
for spec in json.loads((output / "spec.json").read_text(encoding="utf-8")):
    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = Cm(21), Cm(29.7)
    section.top_margin = section.bottom_margin = Cm(1.9)
    section.left_margin = section.right_margin = Cm(2.2)
    for name, size in [("Normal", 11), ("Title", 24), ("Heading 1", 13)]:
        style = doc.styles[name]
        style.font.name, style.font.size = "Microsoft YaHei", Pt(size)
        style.font.color.rgb = RGBColor.from_string("000000" if name == "Title" else "18372E")
        fonts = style.element.get_or_add_rPr().get_or_add_rFonts()
        for attribute in ["asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme"]:
            fonts.attrib.pop(qn("w:" + attribute), None)
        for script in ["ascii", "hAnsi", "eastAsia", "cs"]:
            fonts.set(qn("w:" + script), "Microsoft YaHei")
        for border in list(style.element.iter(qn("w:pBdr"))):
            border.getparent().remove(border)
        style.paragraph_format.space_after = Pt(6)
        style.paragraph_format.line_spacing = 1.15
    title = doc.add_paragraph(spec["name"], "Title")
    title.paragraph_format.space_after = Pt(10)
    doc.add_paragraph("项目  【项目名称】")
    doc.add_paragraph("周期或会议时间  【报告周期】    负责人  【负责人】")
    for item in spec["sections"]:
        doc.add_heading(item["title"], 1)
        for field in item["labels"]:
            p = doc.add_paragraph()
            p.add_run(field + "  ").bold = True
            p.add_run("【" + field + "】")
    footer = section.footer.paragraphs[0]
    footer.alignment = 2
    run = footer.add_run("第 ")
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    code = OxmlElement("w:instrText")
    code.text = " PAGE "
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    for element in [begin, code, end]:
        footer.add_run()._r.append(element)
    footer.add_run(" 页")
    doc.core_properties.title = spec["name"] + " 可编辑模板"
    doc.save(output / (spec["id"] + ".docx"))
print("Three DOCX templates created")
