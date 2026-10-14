import re
import zipfile

from docx import Document
from docx.oxml.ns import qn
from lxml import etree


def field_instructions(document):
    return [node.text or "" for node in document.element.iter(qn("w:instrText"))] + [
        node.get(qn("w:instr"), "") for node in document.element.iter(qn("w:fldSimple"))
    ]


def inspect_word(path):
    document = Document(path)
    paragraphs = document.paragraphs
    candidates = []
    for index, paragraph in enumerate(paragraphs):
        text = paragraph.text.strip()
        if text and (
            paragraph.style.name.startswith("Heading")
            or (
                len(text) <= 100
                and re.match(r"^(第.+[章节]|[一二三四五六七八九十]+[、.]|\d+(\.\d+)*[.、\s])", text)
            )
        ):
            candidates.append({"paragraph_id": index, "text": paragraph.text, "style": paragraph.style.name})
    text = "\n".join(p.text for p in paragraphs)
    text += "\n" + "\n".join(" | ".join(c.text for c in r.cells) for t in document.tables for r in t.rows)
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        external_resources = False
        additional_revision = False
        for name in names:
            if name.endswith(".rels"):
                relationships = etree.fromstring(
                    archive.read(name), etree.XMLParser(resolve_entities=False, no_network=True)
                )
                if any(
                    node.get("TargetMode") == "External" and not node.get("Type", "").endswith("/hyperlink")
                    for node in relationships
                ):
                    external_resources = True
            if name.startswith("word/") and name.endswith(".xml") and name != "word/document.xml":
                part = etree.fromstring(
                    archive.read(name), etree.XMLParser(resolve_entities=False, no_network=True)
                )
                if any(
                    node.tag in {qn("w:ins"), qn("w:del"), qn("w:moveFrom"), qn("w:moveTo")}
                    for node in part.iter()
                ):
                    additional_revision = True
    risks = []
    if external_resources:
        risks.append("外部图片／模板或其他外部资源")
    if additional_revision:
        risks.append("未决修订")
    if any(name.startswith("_xmlsignatures/") for name in names):
        risks.append("数字签名")
    for name, label in [
        ("ins", "未决修订"),
        ("del", "未决修订"),
        ("moveFrom", "未决修订"),
        ("moveTo", "未决修订"),
        ("altChunk", "外部导入内容"),
    ]:
        if any(True for _ in document.element.iter(qn(f"w:{name}"))):
            risks.append(label)
    protection = document.settings.element.find(qn("w:documentProtection"))
    if protection is not None and protection.get(qn("w:enforcement"), "1") not in {"0", "false", "off"}:
        risks.append("文档保护")
    return {
        "kind": "docx",
        "text": text[:100000],
        "text_characters": len(text),
        "text_truncated": len(text) > 100000,
        "paragraph_count": len(paragraphs),
        "heading_candidates": candidates[:150],
        "heading_candidates_truncated": len(candidates) > 150,
        "inline_images": len(document.inline_shapes),
        "floating_images": len(list(document.element.iter(qn("wp:anchor")))),
        "sections": len(document.sections),
        "tables": len(document.tables),
        "has_toc": any(
            re.match(r"\s*TOC\b", instruction, re.I) for instruction in field_instructions(document)
        ),
        "possible_static_toc": any(p.text.strip().lower() in {"目录", "contents", "table of contents"} for p in paragraphs),
        "editing_risks": sorted(set(risks)),
    }
