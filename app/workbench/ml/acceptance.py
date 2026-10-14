"""Write actual synthetic regression results and executed-source evidence."""

import csv
import hashlib
import importlib.metadata
import json
import platform
import sys
from pathlib import Path

from app.workbench.ml.contracts import digest
from app.workbench.ml.split import make_split
from app.workbench.ml.train import evaluate, freeze, predict, select
from tests.test_ml_core import bundles, fixture


def run(output):
    output.mkdir(parents=True, exist_ok=False)
    rows, plan = fixture()
    raw_bytes = json.dumps(rows, ensure_ascii=False, sort_keys=True).encode()
    plan.dataset_ref.logical_hash = hashlib.sha256(raw_bytes).hexdigest()
    plan.dataset_ref.file_sha256 = hashlib.sha256(raw_bytes).hexdigest()
    plan.dataset_ref.schema_hash = digest([f.model_dump(mode="json") for f in plan.features])
    plan.dataset_ref.governance_hash = digest({"purpose": "synthetic_development_acceptance"})
    split = make_split(rows, plan)
    train, validation, test = bundles(rows, split)
    result = select(train, validation, plan, split["hash"])
    frozen = freeze(result, plan, split)
    scores = evaluate(frozen, test, plan, frozen.freeze_hash)
    predictions = predict(frozen, test, plan, [(f.name, f.kind, f.unit) for f in plan.features])
    evidence = {"level": "synthetic_compute_only", "selected": result.selected, "fits": result.fits,
                "validation": result.validation, "test": scores, "freeze_hash": frozen.freeze_hash,
                "model_hash": frozen.model_hash, "resource_isolation": "NOT_VERIFIED",
                "raw_replay": "NOT_IMPLEMENTED", "production_enabled": False}
    for name, value in (("plan.json", plan.model_dump(mode="json")), ("split.json", split), ("results.json", evidence),
                        ("environment.json", {"python": platform.python_version(), "platform": platform.platform(),
                         "packages": {k: importlib.metadata.version(k) for k in ["numpy", "scipy", "scikit-learn", "pydantic", "joblib", "threadpoolctl"]}})):
        (output / name).write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    (output / "synthetic-rows.json").write_bytes(raw_bytes)
    (output / "trusted-model.internal.pkl").write_bytes(frozen.model_bytes)
    with (output / "predictions.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=["row_id", "prediction"])
        writer.writeheader()
        writer.writerows(predictions)
    source = output / "executed-source"
    source.mkdir()
    for path in Path(__file__).parent.glob("*.py"):
        (source / path.name).write_bytes(path.read_bytes())
    root = Path(__file__).resolve().parents[3]
    (source / "test_ml_core.py").write_bytes((root / "tests/test_ml_core.py").read_bytes())
    (output / "requirements-ml.lock").write_bytes((root / "requirements-ml.lock").read_bytes())
    (output / "requirements-ml-test.lock").write_bytes((root / "requirements-ml-test.lock").read_bytes())
    manifest = {"scope": "synthetic reference evidence; raw cleaning/authorized export not implemented",
                "files": {str(p.relative_to(output)).replace("\\", "/"): hashlib.sha256(p.read_bytes()).hexdigest()
                          for p in output.rglob("*") if p.is_file()}}
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(json.dumps({"selected": result.selected, "mae": scores["mae"], "fits": result.fits,
                      "test_rows": len(test), "production_enabled": False}))


if __name__ == "__main__":
    run(Path(sys.argv[1]))
