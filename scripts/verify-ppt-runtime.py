"""No-network production-image generation/render acceptance on synthetic content."""
import json
import tempfile
from pathlib import Path

from pptx import Presentation
from pypdf import PdfReader

from app.workbench.runner import render

with tempfile.TemporaryDirectory(prefix="ppt-validation-") as temporary:
    root = Path(temporary)
    plan = {"title": "Synthetic PPT acceptance", "summary": "No customer data", "ppt": {"theme": "emerald"},
            "slides": [{"title": "Synthetic report", "bullets": ["Controlled native content"], "layout": "cover"},
                       {"title": "Verified data", "bullets": [], "layout": "chart"}],
            "verified_analysis": {"plan": {"chart": "bar", "value": "amount", "group_by": ["region"]},
                                  "columns": ["region", "amount"], "table": [{"region": "A", "amount": 30.15}, {"region": "B", "amount": 8.75}]}}
    result = render(plan, ["pptx"], root, [])
    presentation = Presentation(root / "presentation.pptx")
    assert len(presentation.slides) == 2
    chart = next(shape.chart for slide in presentation.slides for shape in slide.shapes if shape.has_chart)
    assert chart.series[0].values == (30.15, 8.75)
    assert len(PdfReader(root / "presentation.pdf").pages) == 2
    assert result["validation"]["presentation.pptx"]["wps"] == "not_run"
    assert (root / "ppt-edit-log.json").exists()
    print(json.dumps({"result": "native_ppt_and_linux_pdf_passed", "pages": 2, "chart_values": [30.15, 8.75]}))
