"""Native Office/WPS checks on copied synthetic Word/PPT files only."""

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pythoncom
import win32com.client

sys.stdout.reconfigure(encoding="utf-8")
parser = argparse.ArgumentParser()
parser.add_argument("engine", choices=["microsoft", "wps"])
parser.add_argument("kind", choices=["word", "ppt"])
parser.add_argument("--source", required=True)
parser.add_argument("--label", required=True)
parser.add_argument("--owned-pid", type=int)
args = parser.parse_args()
source = Path(args.source).resolve()
if (
    not source.is_relative_to(Path.cwd().resolve())
    or source.suffix != {"word": ".docx", "ppt": ".pptx"}[args.kind]
):
    raise SystemExit("Only workspace synthetic source files are accepted")
root = Path("data/office-compat") / args.engine / args.label
root.mkdir(parents=True, exist_ok=True)
local, saved = root / ("input" + source.suffix), root / ("saved" + source.suffix)
if args.owned_pid:
    marker = Path(f"data/office-compat/microsoft-{args.kind}-launcher.pid")
    if args.engine != "microsoft" or int(marker.read_text().strip()) != args.owned_pid or not local.exists():
        raise SystemExit("Dedicated launcher marker/input does not match")
    if hashlib.sha256(local.read_bytes()).digest() != hashlib.sha256(source.read_bytes()).digest():
        raise SystemExit("Dedicated launcher's synthetic input changed")
else:
    shutil.copyfile(source, local)
if args.engine == "microsoft" and not args.owned_pid:
    startup = subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = 0
    executable = Path(r"C:\Program Files\Microsoft Office\root\Office16") / (
        "WINWORD.EXE" if args.kind == "word" else "POWERPNT.EXE"
    )
    if not executable.is_file():
        raise SystemExit("Verified Microsoft Office binary unavailable")
    arguments = (
        [str(executable), "/x", "/q", str(local.resolve())]
        if args.kind == "word"
        else [str(executable), "/AUTOMATION"]
    )
    launcher = subprocess.Popen(arguments, startupinfo=startup)
    args.owned_pid = launcher.pid
    Path(f"data/office-compat/microsoft-{args.kind}-launcher.pid").write_text(str(launcher.pid))
profile = {
    "engine": args.engine,
    "kind": args.kind,
    "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
    "status": "not_run",
    "visual": "pending_review",
    "steps": [],
}
app, document, owned = None, None, False
pythoncom.CoInitialize()
try:
    identifier = {
        ("microsoft", "word"): "Word.Application",
        ("wps", "word"): "kwps.Application",
        ("microsoft", "ppt"): "PowerPoint.Application",
        ("wps", "ppt"): "kwpp.Application",
    }[args.engine, args.kind]
    print("Starting isolated native check: " + identifier, flush=True)
    if args.owned_pid:
        from native_office_instance import native_application

        for attempt in range(20):
            try:
                app = native_application(args.owned_pid, args.kind)
                break
            except Exception:
                if attempt == 19:
                    raise
                time.sleep(0.5)
    else:
        app = win32com.client.DispatchEx(identifier)
    profile.update(version=str(app.Version), application_path=str(app.Path))
    is_wps = "kingsoft" in profile["application_path"].lower()
    if (
        is_wps != (args.engine == "wps")
        or args.engine == "microsoft"
        and not profile["version"].startswith("16.")
    ):
        raise RuntimeError("Native engine identity mismatch; no documents touched")
    collection = app.Documents if args.kind == "word" else app.Presentations
    if args.owned_pid:
        if args.kind == "ppt" and collection.Count == 0:
            document = None
        elif collection.Count == 1 and Path(str(collection(1).FullName)).resolve() == local.resolve():
            document = collection(1)
        else:
            raise RuntimeError("Dedicated instance does not contain exactly the synthetic input")
    elif collection.Count:
        raise RuntimeError("Native instance has existing user documents; refused to touch them")
    owned = True
    app.AutomationSecurity = 3
    if args.kind == "word":
        app.Visible = False
        app.DisplayAlerts = 0
        if document is None:
            document = app.Documents.Open(str(local.resolve()), False, False, False)
        profile.update(
            toc_count=int(document.TablesOfContents.Count),
            inline_images=int(document.InlineShapes.Count),
            tables=int(document.Tables.Count),
        )
        assert profile["toc_count"] >= 1 and profile["inline_images"] >= 1 and profile["tables"] >= 1
        document.Fields.Update()
        for index in range(1, document.TablesOfContents.Count + 1):
            document.TablesOfContents(index).Update()
        profile["pages"] = int(document.ComputeStatistics(2))
        profile["steps"].append("native_toc_update_image_table_and_pages")
        document.Content.InsertAfter("\n合成兼容验收临时文字\n")
        assert "合成兼容验收临时文字" in document.Content.Text
        document.ExportAsFixedFormat(str((root / "document.pdf").resolve()), 17)
        if args.engine == "microsoft":
            document.SaveAs2(str(saved.resolve()), FileFormat=12)
        else:
            document.SaveAs(str(saved.resolve()), FileFormat=12)
        document.Close(False)
        document = app.Documents.Open(str(saved.resolve()), False, True, False)
        assert "合成兼容验收临时文字" in document.Content.Text
        assert document.TablesOfContents.Count >= 1
    else:
        if document is None:
            document = app.Presentations.Open(str(local.resolve()), 0, 0, 0)
        count = int(document.Slides.Count)
        profile["slides"] = count
        assert count == 6
        title_shape = next(shape for shape in document.Slides(1).Shapes if str(shape.Name) == "WB:title")
        original = str(title_shape.TextFrame.TextRange.Text)
        title_shape.TextFrame.TextRange.Text = original + "（合成编辑验证）"
        assert "合成编辑验证" in title_shape.TextFrame.TextRange.Text
        title_shape.TextFrame.TextRange.Text = original
        charts = [shape for slide in document.Slides for shape in slide.Shapes if shape.HasChart]
        assert len(charts) == 1
        values = tuple(float(v) for v in charts[0].Chart.SeriesCollection(1).Values)
        assert len(values) == 2 and abs(values[0] - 30.15) < 1e-8 and abs(values[1] - 8.75) < 1e-8
        profile["steps"].append("native_chart_values_and_slide_text_edit")
        document.SaveAs(str((root / "presentation.pdf").resolve()), 32)
        document.SaveAs(str(saved.resolve()), 24)
        document.Close()
        document = None
        if args.engine == "microsoft":
            # Hidden PowerPoint exits after closing its last presentation.
            # Reopen in a fresh dedicated Microsoft process, as a user would.
            startup = subprocess.STARTUPINFO()
            startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            startup.wShowWindow = 0
            launcher = subprocess.Popen(
                [str(Path(profile["application_path"]) / "POWERPNT.EXE"), "/AUTOMATION"], startupinfo=startup
            )
            profile["reopen_pid"] = launcher.pid
            Path("data/office-compat/microsoft-ppt-launcher.pid").write_text(str(launcher.pid))
            from native_office_instance import native_application

            for attempt in range(20):
                try:
                    app = native_application(launcher.pid, "ppt")
                    if (
                        str(app.Version).startswith("16.")
                        and "kingsoft" not in str(app.Path).lower()
                        and app.Presentations.Count == 0
                    ):
                        break
                except Exception:
                    if attempt == 19:
                        raise
                time.sleep(0.5)
            else:
                raise RuntimeError("Dedicated Microsoft reopen process unavailable")
        document = app.Presentations.Open(str(saved.resolve()), -1, 0, 0)
        assert document.Slides.Count == count
        assert sum(1 for slide in document.Slides for shape in slide.Shapes if shape.HasChart) == 1
    profile["steps"].append("save_close_reopen_and_source_unchanged")
    assert hashlib.sha256(source.read_bytes()).hexdigest() == profile["source_sha256"]
    profile.update(status="functional_pass", saved_sha256=hashlib.sha256(saved.read_bytes()).hexdigest())
except Exception as error:
    profile.update(status="failed_or_blocked", error=str(error)[:350])
    raise
finally:
    try:
        if document is not None:
            document.Close(False) if args.kind == "word" else document.Close()
        if app is not None and owned:
            app.Quit()
    except Exception as cleanup_error:
        profile["cleanup_note"] = type(cleanup_error).__name__ + ": application may have already exited"
    (root / "acceptance.json").write_text(json.dumps(profile, ensure_ascii=False, indent=2), encoding="utf-8")
    pythoncom.CoUninitialize()
print(json.dumps(profile, ensure_ascii=False), flush=True)
