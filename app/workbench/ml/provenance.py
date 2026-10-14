"""Capture fixed cleaning Python sources; never capture environment secrets."""
import base64
import hashlib
from pathlib import Path

FILES = ("app/workbench/data/engine.py", "app/workbench/data/readers.py", "app/workbench/data/contracts.py", "app/workbench/data/workbook.py", "app/workbench/runner.py")
ROOT = Path(__file__).resolve().parents[3]


def capture():
    sources = {name: (ROOT / name).read_bytes() for name in FILES}
    if sum(map(len, sources.values())) > 250_000:
        raise ValueError("cleaning_source_snapshot_limit")
    return {name: base64.b64encode(content).decode() for name, content in sources.items()}


def unchanged(snapshot):
    if snapshot != capture():
        raise ValueError("cleaning_source_changed_during_execution")
    return {name: hashlib.sha256(base64.b64decode(value, validate=True)).hexdigest() for name, value in snapshot.items()}
