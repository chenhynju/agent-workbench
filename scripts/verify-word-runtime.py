"""Isolated production-image Word/UNO acceptance; synthetic data only."""
import json
import tempfile
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn
from PIL import Image

from app.workbench.runner import extract, render

with tempfile.TemporaryDirectory(prefix="word-validation-") as root:
    folder = Path(root)
    source = folder / "synthetic.docx"
    picture = folder / "synthetic.png"
    Image.new("RGB", (100, 50), "blue").save(picture)
    document = Document()
    document.add_paragraph("1. Project overview")
    document.add_paragraph("Synthetic acceptance text. Keep this original body.")
    document.add_picture(str(picture))
    document.add_page_break()
    document.add_paragraph("2. Delivery scope")
    document.add_paragraph("The deliverable is an editable copy, with a real index and page field.")
    document.add_table(rows=1, cols=1).cell(0, 0).text = "Preserved table"
    document.save(source)
    plan = {"title": "Synthetic document", "summary": "Synthetic acceptance only", "word": {
        "body_font": "Noto Sans CJK SC", "body_size": 11, "heading_font": "Noto Sans CJK SC",
        "headings": [{"paragraph_id": 0, "expected_text": "1. Project overview", "level": 1},
                     {"paragraph_id": 4, "expected_text": "2. Delivery scope", "level": 1}],
        "center_inline_images": True, "header_text": "Synthetic report", "page_numbers": True,
        "toc": True, "abstract": "Synthetic report describing editable Office deliverables.",
    }}
    result = render(plan, ["docx"], folder, [str(source)])
    log = json.loads((folder / "word-edit-log.json").read_text(encoding="utf-8"))
    print(json.dumps({"validation": result["validation"], "field_update": log["field_update"],
                      "warnings": result["warnings"]}, ensure_ascii=False), flush=True)
    assert log["fields"] == "updated_by_libreoffice", log["field_update"]
    assert log["field_update"]["indexes"] >= 1
    output = Document(folder / "document.docx")
    assert len(output.inline_shapes) == 1
    assert output.tables[0].cell(0, 0).text == "Preserved table"
    assert any("Keep this original body" in p.text for p in output.paragraphs)
    assert len(list(output.element.iter(qn("w:hyperlink")))) >= 2
    assert (folder / "document.pdf").exists()
    text = extract(folder / "document.pdf")["text"]
    assert "Project overview" in text and "Delivery scope" in text
    assert "目录需更新" not in text
    from pypdf import PdfReader
    assert all("Synthetic report" in page.extract_text() for page in PdfReader(folder / "document.pdf").pages)
    print("Isolated Word edit, UNO index/page update, editable file and PDF acceptance passed.")
