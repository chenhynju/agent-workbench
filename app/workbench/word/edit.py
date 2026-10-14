import hashlib
import json
import re

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt
from docx.text.paragraph import Paragraph
from docx.text.run import Run

from app.workbench.contracts import WordOptions
from app.workbench.word.inspect import inspect_word


def all_paragraphs(document):
    roots = [document.element.body]
    seen = set()
    for section in document.sections:
        for part in (
            section.header,
            section.first_page_header,
            section.even_page_header,
            section.footer,
            section.first_page_footer,
            section.even_page_footer,
        ):
            # Reading existing parts must not materialize empty headers/footers.
            if part._has_definition and id(part._element) not in seen:
                seen.add(id(part._element))
                roots.append(part._element)
    for root in roots:
        for element in root.iter(qn("w:p")):
            yield Paragraph(element, document)


def replace_preserving_runs(paragraph, find, replacement):
    if not isinstance(find, str) or not find or not isinstance(replacement, str):
        raise ValueError("文字替换必须提供非空查找内容和字符串新内容")
    runs = [Run(element, paragraph) for element in paragraph._p.iter(qn("w:r"))]
    text = "".join(run.text for run in runs)
    if find not in text:
        return 0
    if any(True for _ in paragraph._p.iter(qn("w:fldChar"))) or any(
        True for _ in paragraph._p.iter(qn("w:fldSimple"))
    ):
        raise ValueError("替换位置包含域，请先选择不跨域的文本")
    # Replace from the end so earlier offsets remain stable; preserve surrounding runs.
    matches = list(re.finditer(re.escape(find), text))
    offsets, cursor = [], 0
    for run in runs:
        offsets.append((cursor, cursor + len(run.text)))
        cursor += len(run.text)
    for match in reversed(matches):
        involved = [
            (i, start, end)
            for i, (start, end) in enumerate(offsets)
            if end > match.start() and start < match.end()
        ]
        if not involved:
            continue
        if any(runs[i]._r.getparent() is not paragraph._p for i, _, _ in involved):
            raise ValueError("替换位置涉及超链接或嵌套对象，当前不自动修改")
        if any(runs[i]._r.find(qn("w:drawing")) is not None for i, _, _ in involved):
            raise ValueError("替换位置涉及图片，当前不自动修改")
        first, begin, _ = involved[0]
        last, last_begin, _ = involved[-1]
        prefix = runs[first].text[: match.start() - begin]
        suffix = runs[last].text[match.end() - last_begin :]
        runs[first].text = prefix + replacement + (suffix if first == last else "")
        for i, _, _ in involved[1:]:
            runs[i].text = suffix if i == last else ""
    return len(matches)


def field(paragraph, instruction, placeholder):
    for kind, text in [
        ("begin", None),
        (None, instruction),
        ("separate", None),
        (None, placeholder),
        ("end", None),
    ]:
        run = paragraph.add_run()
        if kind:
            node = OxmlElement("w:fldChar")
            node.set(qn("w:fldCharType"), kind)
            if kind == "begin":
                node.set(qn("w:dirty"), "true")
        else:
            node = OxmlElement("w:instrText" if text == instruction else "w:t")
            node.set(qn("xml:space"), "preserve")
            node.text = text
        run._r.append(node)


def block(document, tag, title, text=None, instruction=None):
    body = document.element.body
    for existing in list(body):
        if existing.tag == qn("w:sdt"):
            mark = existing.find("w:sdtPr/w:tag", existing.nsmap)
            if mark is not None and mark.get(qn("w:val")) == tag:
                body.remove(existing)
    element = OxmlElement("w:sdt")
    properties = OxmlElement("w:sdtPr")
    marker = OxmlElement("w:tag")
    marker.set(qn("w:val"), tag)
    properties.append(marker)
    element.append(properties)
    content = OxmlElement("w:sdtContent")
    element.append(content)
    heading = Paragraph(OxmlElement("w:p"), document)
    heading.add_run(title).bold = True
    content.append(heading._p)
    paragraph = Paragraph(OxmlElement("w:p"), document)
    if instruction:
        field(paragraph, instruction, "目录需更新域后显示实际条目与页码")
    else:
        paragraph.add_run(text)
    content.append(paragraph._p)
    body.insert(0, element)


def edit_word(source, target, options=None, edits=None):
    if source.resolve() == target.resolve():
        raise ValueError("不能覆盖原始Word文件，请使用新副本路径")
    options = WordOptions.model_validate(options or {})
    profile = inspect_word(source)
    if profile["editing_risks"]:
        raise ValueError("当前不修改含以下内容的文档：" + "、".join(profile["editing_risks"]))
    document = Document(source)
    original = source.read_bytes()
    warnings, changes = [], []
    paragraphs = list(document.paragraphs)
    for assignment in options.headings:
        if assignment.paragraph_id >= len(paragraphs):
            raise ValueError("标题段落ID越界，请重新识别文档")
        paragraph = paragraphs[assignment.paragraph_id]
        if paragraph.text != assignment.expected_text:
            raise ValueError("标题原文不匹配，停止修改以避免定位错误")
        paragraph.style = document.styles[f"Heading {assignment.level}"]
        changes.append({"op": "heading", **assignment.model_dump()})
    for edit in edits or []:
        if edit.get("op") != "replace_text":
            raise ValueError("Word不支持该编辑操作：" + str(edit.get("op")))
        count = sum(
            replace_preserving_runs(p, edit.get("find"), edit.get("replace"))
            for p in all_paragraphs(document)
        )
        if not count:
            raise ValueError("未找到需替换的文字，不生成未修改的成功文件")
        changes.append({"op": "replace_text", "matches": count, "find": edit["find"]})
    for paragraph in all_paragraphs(document):
        is_header = paragraph._p.getroottree().getroot().tag in {qn("w:hdr"), qn("w:ftr")}
        if is_header:
            continue
        heading = re.fullmatch(r"Heading ([1-9])", paragraph.style.name)
        font = options.heading_font if heading else options.body_font
        size = (
            (
                options.heading_sizes[int(heading[1]) - 1]
                if heading and options.heading_sizes and int(heading[1]) <= 3
                else None
            )
            if heading
            else options.body_size
        )
        if options.line_spacing is not None:
            paragraph.paragraph_format.line_spacing = options.line_spacing
        if options.paragraph_spacing is not None:
            paragraph.paragraph_format.space_after = Pt(options.paragraph_spacing)
        for element in paragraph._p.iter(qn("w:r")):
            run = Run(element, paragraph)
            if font:
                run.font.name = font
                run._r.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), font)
            if size:
                run.font.size = Pt(size)
        if options.center_inline_images and paragraph._p.find(".//" + qn("wp:inline")) is not None:
            if paragraph.text.strip():
                warnings.append("图片与文字混排段落未自动居中，避免改变正文对齐。")
            else:
                paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    if options.center_inline_images and profile["floating_images"]:
        warnings.append("浮动图片未自动调整，请在Word核对锚点与版式。")
    if options.page_start is not None and options.page_start_section is None:
        raise ValueError("重启页码需要明确正文起始分节编号（从0开始）")
    if options.page_start_section is not None and options.page_start is None:
        raise ValueError("指定页码起始分节时必须同时指定起始页码")
    if options.page_start is not None and not options.page_numbers:
        raise ValueError("重启页码需要启用页码操作")
    if options.page_start_section is not None and options.page_start_section >= len(document.sections):
        raise ValueError("页码起始分节不存在")
    seen_headers, seen_footers = set(), set()
    for index, section in enumerate(document.sections):
        if options.different_first_page is not None:
            section.different_first_page_header_footer = options.different_first_page
        if options.header_text is not None and id(section.header._element) not in seen_headers:
            seen_headers.add(id(section.header._element))
            if options.header_text and any(p.text.strip() for p in section.header.paragraphs):
                if not any(p.text == options.header_text for p in section.header.paragraphs):
                    raise ValueError("已有页眉内容，请明确替换方案；当前不会追加冲突页眉")
            elif options.header_text:
                section.header.paragraphs[0].text = options.header_text
                section.header.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
        if options.page_numbers:
            variants = [section.footer]
            if document.settings.odd_and_even_pages_header_footer:
                variants.append(section.even_page_footer)
            for footer in variants:
                if id(footer._element) in seen_footers:
                    continue
                seen_footers.add(id(footer._element))
                instructions = [node.text or "" for node in footer._element.iter(qn("w:instrText"))]
                instructions += [
                    node.get(qn("w:instr"), "") for node in footer._element.iter(qn("w:fldSimple"))
                ]
                if any(re.match(r"\s*PAGE\b", text, re.I) for text in instructions):
                    continue
                if any(p.text.strip() for p in footer.paragraphs):
                    raise ValueError("已有页脚文字但没有PAGE域，请明确页码位置；当前不覆盖或重复追加")
                paragraph = footer.paragraphs[0]
                paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
                field(paragraph, " PAGE ", "页码待更新")
        if options.page_start is not None and index == options.page_start_section:
            page = section._sectPr.find(qn("w:pgNumType"))
            if page is None:
                page = OxmlElement("w:pgNumType")
                section._sectPr.append(page)
            page.set(qn("w:start"), str(options.page_start))
            page.set(qn("w:fmt"), "decimal")
    if options.abstract:
        block(document, "workbench-abstract", "摘要（根据所提供材料生成）", text=options.abstract)
    if options.toc:
        has_own = any(node.get(qn("w:val")) == "workbench-toc" for node in document.element.iter(qn("w:tag")))
        if profile["has_toc"] and not has_own:
            raise ValueError("文档已有目录，当前不自动替换；请先明确删除或保留现有目录")
        if profile["possible_static_toc"] and not has_own:
            raise ValueError("发现可能已有静态目录，请先明确处理原目录，避免添加重复目录")
        if not any(re.match(r"Heading [1-3]$", p.style.name) for p in document.paragraphs):
            raise ValueError("文档没有可生成目录的标题，请先指定标题层级")
        block(
            document, "workbench-toc", "目录", instruction=f' TOC \\o "1-{options.toc_levels}" \\h \\z \\u '
        )
    if options.toc or options.page_numbers:
        update = document.settings.element.find(qn("w:updateFields"))
        if update is None:
            update = OxmlElement("w:updateFields")
            document.settings.element.append(update)
        update.set(qn("w:val"), "true")
    target.parent.mkdir(parents=True, exist_ok=True)
    document.save(target)
    verified = Document(target)
    if (
        len(verified.inline_shapes) != profile["inline_images"]
        or len(verified.sections) != profile["sections"]
    ):
        raise ValueError("编辑后图片或分节数量变化，停止发布")
    if source.read_bytes() != original:
        raise ValueError("原始文件发生变化，停止发布")
    if options.toc or options.page_numbers:
        warnings.append("目录／页码已写入字段；实际页码需排版引擎更新并在目标Word版本核对。")
    log = {
        "source_sha256": hashlib.sha256(original).hexdigest(),
        "options": options.model_dump(),
        "changes": changes,
        "preserved_inline_images": profile["inline_images"],
        "preserved_sections": profile["sections"],
        "warnings": list(dict.fromkeys(warnings)),
        "fields": "pending_update" if options.toc or options.page_numbers else "not_requested",
        "microsoft_word_validation": "unverified",
    }
    (target.parent / "word-edit-log.json").write_text(
        json.dumps(log, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return log
