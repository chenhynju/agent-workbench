import json
import subprocess
import tempfile
from pathlib import Path

import openpyxl
import xlsxwriter

with tempfile.TemporaryDirectory() as temp:
    directory = Path(temp)
    source = directory / "formula.xlsx"
    book = xlsxwriter.Workbook(source)
    sheet = book.add_worksheet()
    sheet.write_number("B2", 100)
    sheet.write_number("B3", 200)
    sheet.write_formula("B4", "=SUM(B2:B3)", None, "")
    book.close()
    output = directory / "out"
    output.mkdir()
    subprocess.run(["libreoffice", f"-env:UserInstallation={(directory/'profile').as_uri()}", "--headless",
                    "--convert-to", "xlsx", "--outdir", str(output), str(source)], capture_output=True, check=True, timeout=30)
    result = openpyxl.load_workbook(output / source.name, data_only=True)
    value = result.active["B4"].value
    assert value == 300, value
    print(json.dumps({"formula": "SUM(B2:B3)", "expected": 300, "actual": value, "status": "passed"}))
