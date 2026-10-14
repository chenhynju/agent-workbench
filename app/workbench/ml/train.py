"""Real sklearn compute functions. Only authorized train/validation bundles enter selection.

This module does not dispatch jobs, access databases, or accept serialized external models.
"""

import hashlib
import math
import pickle
from dataclasses import dataclass
from decimal import Decimal

import numpy as np
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyClassifier, DummyRegressor
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.metrics import (
    average_precision_score,
    confusion_matrix,
    f1_score,
    mean_absolute_error,
    r2_score,
    root_mean_squared_error,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.tree import DecisionTreeClassifier, DecisionTreeRegressor
from threadpoolctl import threadpool_limits

from app.workbench.ml.contracts import digest, execution_plan


def matrix(rows, plan):
    output = []
    for row in rows:
        values = []
        for feature in plan.features:
            if feature.name not in row:
                raise ValueError("missing_feature")
            value = row[feature.name]
            if feature.kind == "numeric":
                if isinstance(value, bool):
                    raise ValueError("invalid_numeric_feature")
                number = float(Decimal(str(value))) if value is not None else np.nan
                if value is not None and not math.isfinite(number):
                    raise ValueError("invalid_numeric_feature")
                values.append(number)
            else:
                if value == "__ML_MISSING__":
                    raise ValueError("reserved_missing_category")
                values.append("__ML_MISSING__" if value is None else str(value))
        output.append(values)
    return np.array(output, dtype=object)


def labels(rows, plan):
    if any(r.get(plan.target) is None for r in rows):
        raise ValueError("missing_label_in_bundle")
    if plan.task == "regression":
        if any(isinstance(r[plan.target], bool) for r in rows):
            raise ValueError("invalid_regression_target")
        values = np.array([float(Decimal(str(r[plan.target]))) for r in rows])
        if not np.isfinite(values).all():
            raise ValueError("invalid_regression_target")
        return values
    return np.array([str(r[plan.target]) for r in rows])


def preprocessing(plan):
    numeric = [i for i, f in enumerate(plan.features) if f.kind == "numeric"]
    categorical = [i for i, f in enumerate(plan.features) if f.kind == "categorical"]
    transformers = []
    if numeric:
        transformers.append(("numeric", Pipeline([("impute", SimpleImputer(strategy="median")),
                                                   ("scale", StandardScaler())]), numeric))
    if categorical:
        transformers.append(("categorical", OneHotEncoder(handle_unknown="ignore", sparse_output=False), categorical))
    return ColumnTransformer(transformers, sparse_threshold=0)


def estimator(plan, candidate=None):
    regression = plan.task == "regression"
    if candidate is None:
        return DummyRegressor(strategy="median" if plan.primary_metric == "mae" else "mean") if regression else DummyClassifier(strategy="prior")
    if candidate.algorithm == "linear":
        return Ridge(alpha=candidate.strength) if regression else LogisticRegression(C=candidate.strength, max_iter=500, random_state=plan.seed)
    if candidate.algorithm == "tree":
        cls = DecisionTreeRegressor if regression else DecisionTreeClassifier
        return cls(max_depth=candidate.max_depth, min_samples_leaf=candidate.min_leaf, random_state=plan.seed)
    cls = RandomForestRegressor if regression else RandomForestClassifier
    return cls(n_estimators=candidate.trees, max_depth=candidate.max_depth, min_samples_leaf=candidate.min_leaf,
               random_state=plan.seed, n_jobs=1)


def metrics(model, rows, plan):
    x, y = matrix(rows, plan), labels(rows, plan)
    predictions = model.predict(x)
    if plan.task == "regression":
        result = {"mae": float(mean_absolute_error(y, predictions)),
                  "rmse": float(root_mean_squared_error(y, predictions)),
                  "r2": float(r2_score(y, predictions)) if np.ptp(y) > 0 else None}
    else:
        result = {"f1_macro": float(f1_score(y, predictions, average="macro", zero_division=0)),
                  "classes": model.classes_.tolist(),
                  "confusion_matrix": confusion_matrix(y, predictions, labels=model.classes_).tolist()}
        if plan.task == "binary_classification":
            index = model.classes_.tolist().index(plan.positive_label)
            result["average_precision"] = float(average_precision_score(y == plan.positive_label, model.predict_proba(x)[:, index]))
    result["sample_count"] = len(rows)
    result["errors"] = [{"row_id": row["__wb_row_id"], "actual": actual.item() if hasattr(actual, "item") else actual,
                         "prediction": prediction.item() if hasattr(prediction, "item") else prediction,
                         **({"residual": float(actual - prediction)} if plan.task == "regression" else {"incorrect": bool(actual != prediction)})}
                        for row, actual, prediction in zip(rows, y, predictions)]
    return result


@dataclass
class Selection:
    plan_hash: str
    split_hash: str
    models: dict
    validation: dict
    selected: str
    fits: int
    fitted_row_ids: tuple


@dataclass(frozen=True)
class FrozenModel:
    model: object
    model_bytes: bytes
    model_hash: str
    plan_hash: str
    split_hash: str
    candidate: str
    freeze_hash: str
    test_row_ids: tuple


def select(train_rows, validation_rows, plan, split_hash):
    plan = execution_plan(plan)
    train_ids = {r["__wb_row_id"] for r in train_rows}
    if len(train_ids) != len(train_rows) or len({r["__wb_row_id"] for r in validation_rows}) != len(validation_rows):
        raise ValueError("duplicate_bundle_row_id")
    if train_ids & {r["__wb_row_id"] for r in validation_rows}:
        raise ValueError("overlapping_training_validation")
    if min(len(train_rows), len(validation_rows)) < 20:
        raise ValueError("insufficient_bundle_samples")
    if len(train_rows) + len(validation_rows) > 20000:
        raise ValueError("supervised_sample_limit")
    x, y = matrix(train_rows, plan), labels(train_rows, plan)
    # Conservative pre-fit dense allocation bound including multiple matrix copies.
    width = sum(1 if f.kind == "numeric" else len({str(r[f.name]) for r in train_rows}) + 1 for f in plan.features)
    if width > plan.budget.encoded_features or width * len(train_rows) * 8 * 8 > plan.budget.memory_mb * 1024**2:
        raise ValueError("encoded_feature_or_memory_budget")
    if any(all(r[f.name] is None for r in train_rows) for f in plan.features):
        raise ValueError("all_null_training_feature")
    if plan.task != "regression" and set(y) != set(labels(validation_rows, plan)):
        raise ValueError("class_support_mismatch")
    models, scores = {}, {}
    with threadpool_limits(limits=1):
        for candidate in [None, *plan.candidates]:
            name = candidate.algorithm if candidate else "dummy"
            model = Pipeline([("features", preprocessing(plan)), ("model", estimator(plan, candidate))])
            model.fit(x, y)
            models[name] = model
            scores[name] = metrics(model, validation_rows, plan)
    lower = plan.task == "regression"
    # Stable fixed registry order breaks ties. Baseline remains a valid winner.
    selected = min(scores, key=lambda k: scores[k][plan.primary_metric] * (1 if lower else -1))
    return Selection(plan.digest(), split_hash, models, scores, selected, len(models),
                     tuple(sorted(train_ids | {r["__wb_row_id"] for r in validation_rows})))


def freeze(selection, plan, split_manifest, candidate=None):
    plan = execution_plan(plan)
    if plan.digest() != selection.plan_hash:
        raise ValueError("plan_changed")
    unsigned = {k: v for k, v in split_manifest.items() if k != "hash"}
    if digest(unsigned) != selection.split_hash or split_manifest.get("hash") != selection.split_hash:
        raise ValueError("split_manifest_hash_mismatch")
    if split_manifest.get("plan_hash") != selection.plan_hash:
        raise ValueError("split_plan_hash_mismatch")
    parts = split_manifest["parts"]
    if set(parts["train"]) | set(parts["validation"]) != set(selection.fitted_row_ids):
        raise ValueError("training_split_manifest_mismatch")
    test_ids = tuple(sorted(parts["test"]))
    if len(test_ids) != len(set(test_ids)) or set(test_ids) & set(selection.fitted_row_ids):
        raise ValueError("test_split_overlap")
    name = candidate or selection.selected
    if name != selection.selected:
        raise ValueError("candidate_must_follow_validation_selection")
    model = selection.models[name]
    model_bytes = pickle.dumps(model, protocol=5)
    model_hash = hashlib.sha256(model_bytes).hexdigest()
    payload = {"plan_hash": selection.plan_hash, "split_hash": selection.split_hash,
               "candidate": name, "model_hash": model_hash}
    # Execute the persisted representation in every process, including this one.
    return FrozenModel(pickle.loads(model_bytes), model_bytes, model_hash, selection.plan_hash, selection.split_hash, name, digest(payload), test_ids)


def verify_frozen(frozen, plan):
    if plan.digest() != frozen.plan_hash or hashlib.sha256(frozen.model_bytes).hexdigest() != frozen.model_hash:
        raise ValueError("frozen_model_or_plan_changed")
    # Pickle bytes are not stable across deserialize/serialize cycles (NumPy
    # changes array ownership). Compare two loaded representations to detect
    # mutations while retaining the original persisted byte hash.
    restored = pickle.loads(frozen.model_bytes)
    if pickle.dumps(frozen.model, protocol=5) != pickle.dumps(restored, protocol=5):
        raise ValueError("frozen_model_or_plan_changed")


def evaluate(frozen, test_rows, plan, expected_freeze_hash):
    plan = execution_plan(plan)
    verify_frozen(frozen, plan)
    if expected_freeze_hash != frozen.freeze_hash:
        raise ValueError("freeze_hash_mismatch")
    if tuple(sorted(r["__wb_row_id"] for r in test_rows)) != frozen.test_row_ids:
        raise ValueError("test_bundle_row_ids_mismatch")
    return metrics(frozen.model, test_rows, plan)


def predict(frozen, rows, plan, feature_dictionary):
    plan = execution_plan(plan)
    verify_frozen(frozen, plan)
    expected = [(f.name, f.kind, f.unit) for f in plan.features]
    if feature_dictionary != expected:
        raise ValueError("prediction_schema_or_unit_mismatch")
    ids = [r["__wb_row_id"] for r in rows]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate_prediction_row_id")
    predictions = frozen.model.predict(matrix(rows, plan))
    return [{"row_id": identifier, "prediction": value.item() if hasattr(value, "item") else value}
            for identifier, value in zip(ids, predictions)]
