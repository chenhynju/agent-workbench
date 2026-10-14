"""Real fits in the independent ML environment; no provider/network calls."""


import numpy as np
import pytest
from pydantic import ValidationError

pytest.importorskip("sklearn", reason="Run real ML tests in .ml-venv; Office dependencies remain isolated")

from app.workbench.ml.contracts import ExperimentPlan
from app.workbench.ml.explore import explore
from app.workbench.ml.split import make_split
from app.workbench.ml.train import evaluate, freeze, predict, select


def fixture(task="regression", strategy="random"):
    rows = []
    for i in range(600):
        x = (i % 100) / 10
        rows.append({"__wb_row_id": f"0:{i + 2:04d}", "x": str(x), "category": "A" if i % 2 else "B",
                     "entity": f"{i // 3:04d}", "time": f"2025-{i // 100 + 1:02d}-01T00:00:00Z",
                     "target": str(3 * x + (i % 2) * 2) if task == "regression" else
                     ("yes" if i % 5 == 0 else "no") if task == "binary_classification" else str(i % 3)})
    plan = ExperimentPlan.model_validate({
        "dataset_ref": {"version_id": "golden-synthetic", **{k: "a" * 64 for k in
                        ("logical_hash", "file_sha256", "schema_hash", "governance_hash")}},
        "goal": "合成验收", "task": task, "target": "target", "target_unit": "CNY",
        "label_definition": "fixed synthetic generator", "positive_label": "yes" if task == "binary_classification" else None,
        "sample_unit": "one observation", "prediction_time": "before outcome",
        "features": [{"name": "x", "kind": "numeric", "unit": "count", "available_at": "before_prediction", "privacy": "public"},
                     {"name": "category", "kind": "categorical", "available_at": "before_prediction", "privacy": "public"}],
        "split": {"strategy": strategy, "entity_key": "entity" if strategy != "random" else None,
                  "time_key": "time" if "temporal" in strategy else None,
                  "validation_start": "2025-04-01T00:00:00Z" if "temporal" in strategy else None,
                  "test_start": "2025-06-01T00:00:00Z" if "temporal" in strategy else None},
        "candidates": [{"algorithm": "linear"}, {"algorithm": "tree"}, {"algorithm": "forest"}],
        "primary_metric": "mae" if task == "regression" else "f1_macro",
    })
    return rows, plan


def bundles(rows, split):
    lookup = {r["__wb_row_id"]: r for r in rows}
    return [[lookup[i] for i in split["parts"][part]] for part in ("train", "validation", "test")]


@pytest.mark.parametrize("task", ["regression", "binary_classification", "multiclass_classification"])
def test_real_baseline_selection_freeze_test_and_new_predictions(task):
    rows, plan = fixture(task)
    split = make_split(rows, plan)
    train, validation, test = bundles(rows, split)
    result = select(train, validation, plan, split["hash"])
    assert result.fits == 4 and len(result.validation) == 4
    assert not hasattr(result, "test")
    frozen = freeze(result, plan, split)
    scores = evaluate(frozen, test, plan, frozen.freeze_hash)
    assert scores["sample_count"] == len(test)
    if task == "regression":
        assert result.selected == "linear"
        assert scores["mae"] < .03
        assert result.validation["dummy"]["mae"] > 6
    new = [{"__wb_row_id": "new:1", "x": "1.5", "category": "unseen"}]
    dictionary = [(f.name, f.kind, f.unit) for f in plan.features]
    prediction = predict(frozen, new, plan, dictionary)
    assert prediction[0]["row_id"] == "new:1"
    with pytest.raises(ValueError, match="schema"):
        predict(frozen, new, plan, [("x", "numeric", "wrong")])
    with pytest.raises(ValueError, match="freeze_hash"):
        evaluate(frozen, test, plan, "wrong")
    with pytest.raises(ValueError, match="test_bundle_row_ids"):
        evaluate(frozen, train, plan, frozen.freeze_hash)


@pytest.mark.parametrize("strategy", ["random", "group", "temporal", "temporal_group"])
def test_splits_are_stable_disjoint_and_group_safe(strategy):
    rows, plan = fixture(strategy=strategy)
    split = make_split(rows, plan)
    assert split == make_split(list(reversed(rows)), plan)
    parts = split["parts"]
    flattened = [i for ids in parts.values() for i in ids]
    assert len(flattened) == len(set(flattened)) == len(rows)
    if strategy in {"group", "temporal_group"}:
        lookup = {r["__wb_row_id"]: r for r in rows}
        entities = [{lookup[i]["entity"] for i in parts[p]} for p in ("train", "validation", "test")]
        assert not entities[0] & entities[1] and not entities[0] & entities[2] and not entities[1] & entities[2]


def test_train_only_imputation_and_scaling_no_validation_categories():
    rows, plan = fixture()
    split = make_split(rows, plan)
    train, validation, _ = bundles(rows, split)
    validation = [{**r, "x": "1000000", "category": "validation_only"} for r in validation]
    train[0] = {**train[0], "x": None}
    result = select(train, validation, plan, split["hash"])
    transformer = result.models["linear"].named_steps["features"]
    median = transformer.named_transformers_["numeric"].named_steps["impute"].statistics_[0]
    assert median == np.median([float(r["x"]) for r in train if r["x"] is not None])
    assert "validation_only" not in transformer.named_transformers_["categorical"].categories_[0]


def test_strict_contract_and_unanswered_confirmation():
    _, plan = fixture()
    payload = plan.model_dump(mode="json")
    payload["candidates"][0]["n_jobs"] = -1
    with pytest.raises(ValidationError):
        ExperimentPlan.model_validate(payload)
    plan.questions = ["label timing?"]
    with pytest.raises(ValueError, match="unanswered"):
        plan.confirmable()


def test_model_mutation_after_freeze_rejected():
    rows, plan = fixture()
    split = make_split(rows, plan)
    train, validation, test = bundles(rows, split)
    frozen = freeze(select(train, validation, plan, split["hash"]), plan, split)
    frozen.model.named_steps["model"].coef_[0] += 10
    with pytest.raises(ValueError, match="changed"):
        evaluate(frozen, test, plan, frozen.freeze_hash)


def test_mutated_nested_plan_rejected_before_fitting():
    rows, plan = fixture()
    split = make_split(rows, plan)
    train, validation, _ = bundles(rows, split)
    plan.candidates[0].strength = -1.0
    with pytest.raises(ValidationError):
        select(train, validation, plan, split["hash"])
    with pytest.raises(ValidationError):
        make_split(rows, plan)
    rows, plan = fixture()
    plan.budget.fits = 1
    with pytest.raises(ValidationError, match="fit_budget"):
        plan.confirmable()


@pytest.mark.parametrize("algorithm", ["kmeans", "pca", "isolation_forest"])
def test_real_unlabeled_exploration_never_reports_accuracy(algorithm):
    rng = np.random.default_rng(42)
    values = np.vstack([rng.normal(loc=k * 5, scale=.1, size=(100, 3)) for k in range(3)])
    result = explore(values, algorithm)
    assert not {"accuracy", "precision", "recall", "f1", "roc_auc"} & set(result)
    assert result["algorithm"] == algorithm


def test_invalid_labels_and_repeated_entities_blocked():
    rows, plan = fixture("binary_classification")
    rows = [{**r, "target": "no"} for r in rows]
    with pytest.raises(ValueError, match="binary_label"):
        make_split(rows, plan)
    rows, plan = fixture()
    plan.split.entity_key = "entity"
    with pytest.raises(ValueError, match="repeated_entities"):
        make_split(rows, plan)
