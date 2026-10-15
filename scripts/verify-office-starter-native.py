"""Read-only native opening/export of six copied starter templates; refuses user sessions."""

import argparse
import hashlib
import json
import shutil
import subprocess
import time
from pathlib import Path

import pythoncom
import win32com.client
from native_office_instance import native_application

parser = argparse.ArgumentParser()
parser.add_argument("engine", choices=["microsoft", "wps"])
parser.add_argument("--kind", choices=["word", "ppt"])
args = parser.parse_args()
root = Path("data/office-starter-build") / args.engine
root.mkdir(parents=True, exist_ok=True)
pythoncom.CoInitialize()
receipts = []
for kind, suffix in [("word", "docx"), ("ppt", "pptx")]:
    if args.kind and args.kind != kind:
        continue
    sources = sorted(Path("templates/office-starter/v1").glob("*." + suffix))
    if len(sources) != 3:
        raise RuntimeError("Expected three templates per format")
    copies = []
    for source in sources:
        local = root / source.name
        shutil.copyfile(source, local)
        copies.append(local.resolve())
    app = None
    owned = False
    documents = []
    try:
        if args.engine == "microsoft":
            executable = Path(r"C:\Program Files\Microsoft Office\root\Office16") / (
                "WINWORD.EXE" if kind == "word" else "POWERPNT.EXE"
            )
            startup = subprocess.STARTUPINFO()
            startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            startup.wShowWindow = 0
            arguments = (
                [str(executable), "/x", "/q", str(copies[0])]
                if kind == "word"
                else [str(executable), "/AUTOMATION"]
            )
            launcher = subprocess.Popen(arguments, startupinfo=startup)
            for attempt in range(30):
                try:
                    app = native_application(launcher.pid, kind)
                    break
                except Exception:
                    if attempt == 29:
                        raise
                    time.sleep(0.5)
            if not str(app.Version).startswith("16.") or "kingsoft" in str(app.Path).lower():
                raise RuntimeError("Wrong Microsoft engine")
            collection = app.Documents if kind == "word" else app.Presentations
            if kind == "word":
                if collection.Count != 1 or Path(str(collection(1).FullName)).resolve() != copies[0]:
                    raise RuntimeError("Unexpected document in dedicated Word process")
                documents.append(collection(1))
            elif collection.Count:
                raise RuntimeError("Unexpected Microsoft presentation")
            owned = True
        else:
            app = win32com.client.DispatchEx("kwps.Application" if kind == "word" else "kwpp.Application")
            collection = app.Documents if kind == "word" else app.Presentations
            if collection.Count:
                raise RuntimeError("Existing WPS documents; no operation performed")
            owned = True
        for index, local in enumerate(copies):
            source = sources[index]
            digest = hashlib.sha256(source.read_bytes()).hexdigest()
            if kind == "word":
                document = (
                    documents[0]
                    if args.engine == "microsoft" and index == 0
                    else app.Documents.Open(str(local), False, True, False)
                )
                if document not in documents:
                    documents.append(document)
                document.Fields.Update()
                pdf = root / (source.stem + "-word.pdf")
                document.ExportAsFixedFormat(str(pdf.resolve()), 17)
                pages = int(document.ComputeStatistics(2))
            else:
                document = app.Presentations.Open(str(local), -1, 0, 0)
                documents.append(document)
                pdf = root / (source.stem + "-ppt.pdf")
                document.SaveAs(str(pdf.resolve()), 32)
                pages = int(document.Slides.Count)
            assert source.read_bytes() == local.read_bytes(), "Read-only export changed copy"
            assert hashlib.sha256(source.read_bytes()).hexdigest() == digest
            receipts.append(
                {
                    "file": source.name,
                    "sha256": digest,
                    "engine": args.engine,
                    "version": str(app.Version),
                    "pages": pages,
                    "pdf": str(pdf),
                    "functional": "opened_and_exported",
                    "visual": "pending_review",
                }
            )
            print(json.dumps(receipts[-1]), flush=True)
    finally:
        for document in reversed(documents):
            try:
                document.Close(False) if kind == "word" else document.Close()
            except Exception:
                pass
        if owned:
            try:
                app.Quit()
            except Exception:
                pass
receipt = root / "acceptance.json"
if args.kind and receipt.exists():
    receipts = [
        item
        for item in json.loads(receipt.read_text())
        if item["file"].endswith("." + ("pptx" if args.kind == "word" else "docx"))
    ] + receipts
receipt.write_text(json.dumps(receipts, ensure_ascii=False, indent=2), encoding="utf-8")
pythoncom.CoUninitialize()
