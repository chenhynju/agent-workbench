import hashlib
import os
import re
import uuid
from pathlib import Path


def root():
    path = Path(os.getenv("WORKBENCH_DIR", "data/workbench-files")).resolve()
    path.mkdir(parents=True, exist_ok=True)
    return path


def safe_path(value):
    path = Path(value).resolve()
    if not path.is_relative_to(root()):
        raise ValueError("File outside workbench")
    return path


def directory(identifier):
    if not re.fullmatch(r"[a-f0-9-]{36}", identifier):
        raise ValueError("Invalid workspace ID")
    path = root() / identifier
    path.mkdir(exist_ok=True)
    return path


def save_asset(name, content):
    asset_id = str(uuid.uuid4())
    path = directory(asset_id) / ("source" + Path(name).suffix.lower())
    path.write_bytes(content)
    return asset_id, str(path), hashlib.sha256(content).hexdigest()
