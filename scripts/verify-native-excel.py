"""Local native-engine integration test on disposable synthetic copies only.

Uses registered Office automation APIs, not Linux substitutes. Never uses or
closes a pre-existing user workbook; aborts if the instance already has one.
"""

import argparse
import ctypes
import hashlib
import json
import shutil
import sys
import uuid
from pathlib import Path

import pythoncom
import win32com.client
import win32gui
import win32process


def microsoft_instance(pid):
    """Bind the recorded dedicated process, bypassing the shared ProgID/ROT.

    Microsoft documents EXCEL7/OBJID_NATIVEOM for the native Window object.
    This retrieves the object model only; it does not send UI input.
    """
    windows = []

    def collect(hwnd, _):
        if win32process.GetWindowThreadProcessId(hwnd)[1] == pid:
            windows.append(hwnd)

    win32gui.EnumWindows(collect, None)
    children = []
    for hwnd in windows:
        win32gui.EnumChildWindows(hwnd, lambda child, _: children.append(child), None)
    candidates = [h for h in children if win32gui.GetClassName(h) == "EXCEL7"]
    if not candidates:
        raise RuntimeError("Dedicated Excel process has no native workbook window")
    iid = (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID("00020400-0000-0000-C000-000000000046").bytes_le)
    pointer = ctypes.c_void_p()
    method = ctypes.OleDLL("oleacc").AccessibleObjectFromWindow
    method.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    method.restype = ctypes.c_long
    method(candidates[0], 0xFFFFFFF0, iid, ctypes.byref(pointer))
    if not pointer.value:
        raise RuntimeError("Dedicated Excel native object unavailable")
    window = win32com.client.Dispatch(pythoncom.ObjectFromAddress(pointer.value, pythoncom.IID_IDispatch))
    return window.Application


sys.stdout.reconfigure(encoding="utf-8")
parser = argparse.ArgumentParser()
parser.add_argument("engine", choices=["microsoft", "wps"])
parser.add_argument("--source", default="data/data-acceptance/report.xlsx")
parser.add_argument("--label", default="baseline")
parser.add_argument("--owned-pid", type=int)
args = parser.parse_args()
source = Path(args.source).resolve()
workspace = Path.cwd().resolve()
if not source.is_relative_to(workspace) or source.suffix != ".xlsx":
    raise SystemExit("Only workspace synthetic XLSX files are accepted")
root = workspace / "data" / "office-compat" / args.engine / args.label
root.mkdir(parents=True, exist_ok=True)
input_copy, saved = root / "input.xlsx", root / "saved.xlsx"
shutil.copyfile(source, input_copy)
source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
app, book, owned = None, None, False
profile = {"engine": args.engine, "source_sha256": source_hash, "status": "not_run", "steps": []}
try:
    pythoncom.CoInitialize()
    progid = "Excel.Application" if args.engine == "microsoft" else "ket.Application"
    print("Starting isolated native validation: " + progid, flush=True)
    app = microsoft_instance(args.owned_pid) if args.owned_pid else win32com.client.DispatchEx(progid)
    profile["version"] = str(app.Version)
    profile["build"] = str(app.Build)
    profile["application_path"] = str(app.Path)
    profile["application_name"] = str(app.Name)
    if args.engine == "microsoft" and (
        not profile["version"].startswith("16.") or "kingsoft" in profile["application_path"].lower()
    ):
        raise RuntimeError("COM engine mismatch: Microsoft validation activated another application")
    if args.engine == "wps" and "kingsoft" not in profile["application_path"].lower():
        raise RuntimeError("COM engine mismatch: WPS validation activated another application")
    if args.owned_pid:
        marker = workspace / "data/office-compat/microsoft-launcher.pid"
        if (
            args.engine != "microsoft"
            or int(marker.read_text().strip()) != args.owned_pid
            or win32process.GetWindowThreadProcessId(app.Hwnd)[1] != args.owned_pid
        ):
            raise RuntimeError("Only the recorded dedicated validation launcher can be used")
        for index in range(app.Workbooks.Count, 0, -1):
            candidate = app.Workbooks(index)
            if (
                Path(str(candidate.FullName)).suffix
                or not candidate.Saved
                or candidate.Worksheets.Count != 1
                or candidate.Worksheets(1).UsedRange.Address != "$A$1"
                or candidate.Worksheets(1).UsedRange.Value is not None
            ):
                raise RuntimeError("Dedicated launcher contains nonempty/file workbooks; validation aborted")
            candidate.Close(SaveChanges=False)
    if app.Workbooks.Count != 0:
        raise RuntimeError("Native instance already has workbooks; refused to touch user documents")
    owned = True
    app.Visible = False
    app.DisplayAlerts = False
    app.AutomationSecurity = 3  # Force-disable macros; no global trust changes.
    book = app.Workbooks.Open(str(input_copy), UpdateLinks=0, ReadOnly=False, AddToMru=False)
    profile["steps"].append("open_without_repair_request")
    sheet = book.Worksheets("汇总")
    graph = book.Worksheets("图表")
    assert graph.ChartObjects().Count == 1
    assert str(book.Worksheets("清洗明细").Cells(2, 1).Value) == "001"
    assert abs(float(sheet.Cells(2, 2).Value) - 30.15) < 1e-8
    assert abs(float(sheet.Cells(3, 2).Value) - 8.75) < 1e-8
    assert str(sheet.Cells(5, 2).Formula).upper() == "=SUM(B2:B3)"
    assert abs(float(sheet.Cells(5, 2).Value) - 38.9) < 1e-8
    profile["steps"].append("native_chart_formula_identifier_and_values")
    sheet.Cells(2, 2).Value = 100.15
    app.CalculateFullRebuild() if args.engine == "microsoft" else app.Calculate()
    assert abs(float(sheet.Cells(5, 2).Value) - 108.9) < 1e-8
    values = graph.ChartObjects(1).Chart.SeriesCollection(1).Values
    assert abs(float(values[0]) - 100.15) < 1e-8
    profile["steps"].append("edit_recalculate_and_native_chart_updates")
    sheet.Cells(2, 2).Value = 30.15
    app.CalculateFullRebuild() if args.engine == "microsoft" else app.Calculate()
    assert abs(float(sheet.Cells(5, 2).Value) - 38.9) < 1e-8
    graph.ExportAsFixedFormat(0, str(root / "chart.pdf"))
    sheet.ExportAsFixedFormat(0, str(root / "summary.pdf"))
    book.ExportAsFixedFormat(0, str(root / "workbook.pdf"))
    book.SaveAs(str(saved), FileFormat=51)
    book.Close(SaveChanges=False)
    book = None
    book = app.Workbooks.Open(str(saved), UpdateLinks=0, ReadOnly=True, AddToMru=False)
    assert book.Worksheets("图表").ChartObjects().Count == 1
    assert abs(float(book.Worksheets("汇总").Cells(5, 2).Value) - 38.9) < 1e-8
    assert str(book.Worksheets("清洗明细").Cells(2, 1).Value) == "001"
    assert hashlib.sha256(source.read_bytes()).hexdigest() == source_hash
    profile["steps"].append("save_close_reopen_and_source_unchanged")
    profile.update(
        status="functional_pass",
        saved_sha256=hashlib.sha256(saved.read_bytes()).hexdigest(),
        visual="pending_review",
    )
except Exception as error:
    profile.update(status="failed_or_blocked", error=str(error)[:500])
    print(json.dumps(profile, ensure_ascii=False), flush=True)
    raise
finally:
    if book is not None:
        book.Close(SaveChanges=False)
    if app is not None and owned:
        app.Quit()
    (root / "acceptance.json").write_text(json.dumps(profile, ensure_ascii=False, indent=2), encoding="utf-8")
    pythoncom.CoUninitialize()
print(json.dumps(profile, ensure_ascii=False), flush=True)
