import pytest

pytest.importorskip("sklearn")

from app.workbench.ml.contracts import ExplorationPlan
from app.workbench.ml.entrypoint import execute
from app.workbench.ml.split import make_split
from tests.test_ml_core import bundles, fixture


@pytest.mark.parametrize('algorithm', [None, 'ordinary_least_squares', 'polynomial_ridge'])
def test_fixed_train_test_predict_packets_and_no_test_labels_in_training(algorithm):
    rows, plan = fixture()
    if algorithm:
        from app.workbench.ml.contracts import Candidate
        plan.candidates = [Candidate(algorithm=algorithm)]
    split = make_split(rows, plan)
    train, validation, test = bundles(rows, split)
    packet = {"action": "train", "plan": plan.model_dump(mode="json"), "split": split, "train": train, "validation": validation}
    with pytest.raises(ValueError, match="heldout"):
        execute({**packet, "test": test})
    frozen = execute(packet)
    assert frozen["fits"] == (2 if algorithm else 4) and "test" not in frozen
    sealed = {k: frozen[k] for k in ("frozen", "frozen_sha256", "freeze_hash")}
    scores = execute({"action": "test", "plan": plan.model_dump(mode="json"), "test": test, **sealed})
    assert scores["test"]["sample_count"] == 120 and scores["test"]["mae"] < .03
    with pytest.raises(ValueError, match="hash_mismatch"):
        execute({"action": "test", "plan": plan.model_dump(mode="json"), "test": test, **sealed, "frozen_sha256": "0" * 64})
    with pytest.raises(ValueError, match="row_ids"):
        execute({"action": "test", "plan": plan.model_dump(mode="json"), "test": train, **sealed})
    prediction = execute({"action": "predict", "plan": plan.model_dump(mode="json"), **sealed,
                          "rows": [{"__wb_row_id": "new:1", "x": "1.5", "category": "unseen"}],
                          "feature_dictionary": [(f.name, f.kind, f.unit) for f in plan.features]})
    assert prediction["predictions"][0]["row_id"] == "new:1"


@pytest.mark.parametrize("algorithm", ["kmeans", "pca", "isolation_forest", "gmm", "dbscan", "truncated_svd"])
def test_unlabeled_entrypoint_real_model_and_no_accuracy(algorithm):
    rows, supervised = fixture()
    plan = ExplorationPlan.model_validate({"dataset_ref": supervised.dataset_ref.model_dump(mode="json"), "goal": "inspect structure", "sample_unit": "synthetic event", "features": [f.model_dump(mode="json") for f in supervised.features], "algorithm": algorithm})
    result = execute({"action": "explore", "plan": plan.model_dump(mode="json"), "rows": rows})
    assert result["fits"] == 1 and len(result["row_ids"]) == 600
    assert result["frozen_sha256"] and result["exploration"]["algorithm"] == algorithm
    assert not any(key in result["exploration"] for key in ("accuracy", "test", "f1_macro"))
