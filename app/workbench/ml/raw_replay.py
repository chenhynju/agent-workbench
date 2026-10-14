"""Replay registered originals with the existing cleaning engine, never CSV escapes."""
import base64
import hashlib
import tempfile
from pathlib import Path


def clean(packet):
    from app.workbench.data.engine import execute
    if set(packet) - {"action", "cleaning_plan", "originals", "resource_budget"} or not {"action", "cleaning_plan", "originals"}.issubset(packet) or not 1 <= len(packet["originals"]) <= 5:
        raise ValueError("invalid_raw_replay_packet")
    total = 0
    with tempfile.TemporaryDirectory(prefix="ml-raw-") as directory:
        paths = []
        for index, source in enumerate(packet["originals"]):
            if set(source) != {"suffix", "sha256", "bytes"} or source["suffix"] not in {".csv", ".xlsx"}:
                raise ValueError("invalid_raw_replay_source")
            contents = base64.b64decode(source["bytes"], validate=True)
            total += len(contents)
            if total > 10_000_000 or hashlib.sha256(contents).hexdigest() != source["sha256"]:
                raise ValueError("raw_replay_source_hash_or_size")
            path = Path(directory) / (str(index) + source["suffix"])
            path.write_bytes(contents)
            paths.append(path)
        result = execute(paths, packet["cleaning_plan"])
        return {"cleaned": {k: result[k] for k in ("columns", "numeric_columns", "date_columns", "rows", "content_hash")},
                "operations": packet["cleaning_plan"].get("operations", []), "issues_count": len(result["issues"]),
                "input_rows": result["input_rows"], "output_rows": result["output_rows"]}
