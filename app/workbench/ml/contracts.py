import hashlib
import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class DatasetRef(Strict):
    version_id: str = Field(min_length=1, max_length=100)
    logical_hash: str = Field(pattern="^[a-f0-9]{64}$")
    file_sha256: str = Field(pattern="^[a-f0-9]{64}$")
    schema_hash: str = Field(pattern="^[a-f0-9]{64}$")
    governance_hash: str = Field(pattern="^[a-f0-9]{64}$")


class Feature(Strict):
    name: str = Field(min_length=1, max_length=200)
    kind: Literal["numeric", "categorical"]
    unit: str | None = None
    available_at: Literal["before_prediction"]
    privacy: Literal["public", "internal"]


class SplitSpec(Strict):
    strategy: Literal["random", "group", "temporal", "temporal_group"]
    entity_key: str | None = None
    time_key: str | None = None
    validation_start: str | None = None
    test_start: str | None = None
    gap_days: int = Field(default=0, ge=0, le=366)
    label_horizon_days: int = Field(default=0, ge=0, le=366)

    @model_validator(mode="after")
    def constraints(self):
        if self.strategy in {"group", "temporal_group"} and not self.entity_key:
            raise ValueError("entity_key_required")
        if self.strategy in {"temporal", "temporal_group"}:
            if not all([self.time_key, self.validation_start, self.test_start]):
                raise ValueError("explicit_temporal_boundaries_required")
            if self.gap_days < self.label_horizon_days:
                raise ValueError("gap_must_cover_label_horizon")
        return self


class Candidate(Strict):
    algorithm: Literal["linear", "tree", "forest", "ordinary_least_squares", "lasso", "elastic_net",
                       "polynomial_ridge", "bayesian_ridge", "kernel_ridge", "svm", "knn",
                       "gaussian_nb", "lda", "qda", "gradient_boosting", "gaussian_process"]
    strength: float = Field(default=1.0, gt=0, le=100, allow_inf_nan=False)
    max_depth: int = Field(default=6, ge=1, le=12)
    trees: int = Field(default=40, ge=1, le=100)
    min_leaf: int = Field(default=2, ge=2, le=100)
    # Omit unset extension fields: frozen v1 plans must retain their exact hash.
    degree: int | None = Field(default=None, ge=2, le=3, exclude_if=lambda v: v is None)
    l1_ratio: float | None = Field(default=None, ge=0, le=1, exclude_if=lambda v: v is None)
    neighbors: int | None = Field(default=None, ge=1, le=31, exclude_if=lambda v: v is None)
    kernel: Literal['linear', 'rbf', 'poly'] | None = Field(default=None, exclude_if=lambda v: v is None)
    reg_param: float | None = Field(default=None, ge=0, le=1, exclude_if=lambda v: v is None)

    @model_validator(mode='after')
    def extension_options(self):
        allowed = {'degree': {'polynomial_ridge', 'svm'}, 'l1_ratio': {'elastic_net'},
                   'neighbors': {'knn'}, 'kernel': {'svm', 'kernel_ridge'}, 'reg_param': {'qda'}}
        for option, algorithms in allowed.items():
            if getattr(self, option) is not None and self.algorithm not in algorithms:
                raise ValueError('algorithm_option_mismatch')
        return self


class Budget(Strict):
    fits: int = Field(default=4, ge=1, le=4)
    wall_seconds: int = Field(default=120, ge=1, le=900)
    memory_mb: int = Field(default=512, ge=128, le=2048)
    encoded_features: int = Field(default=1000, ge=1, le=1000)


class ExperimentPlan(Strict):
    schema_version: Literal[1] = 1
    dataset_ref: DatasetRef
    goal: str = Field(min_length=1, max_length=2000)
    task: Literal["regression", "binary_classification", "multiclass_classification"]
    target: str = Field(min_length=1, max_length=200)
    target_unit: str | None = None
    label_definition: str = Field(min_length=1, max_length=1000)
    positive_label: str | None = None
    sample_unit: str = Field(min_length=1, max_length=1000)
    prediction_time: str = Field(min_length=1, max_length=1000)
    features: list[Feature] = Field(min_length=1, max_length=100)
    split: SplitSpec
    candidates: list[Candidate] = Field(min_length=1, max_length=3)
    primary_metric: Literal["mae", "rmse", "f1_macro", "average_precision"]
    seed: int = Field(default=42, ge=0, le=4294967295)
    budget: Budget = Field(default_factory=Budget)
    questions: list[str] = Field(default_factory=list, max_length=10)
    resource_profile: Literal["local-cpu-development-v1"] = "local-cpu-development-v1"

    @model_validator(mode="after")
    def compatible(self):
        names = [f.name for f in self.features]
        if len(names) != len(set(names)) or self.target in names or any(n.startswith("__wb_") for n in names):
            raise ValueError("invalid_feature_selection")
        if self.split.entity_key in names or self.split.time_key in names:
            raise ValueError("entity_and_time_are_not_features")
        if self.task == "regression":
            if self.primary_metric not in {"mae", "rmse"} or not self.target_unit:
                raise ValueError("regression_metric_and_unit_required")
            if any(c.algorithm in {'gaussian_nb', 'lda', 'qda'} for c in self.candidates):
                raise ValueError('classification_algorithm_for_regression')
        elif self.primary_metric not in {"f1_macro", "average_precision"}:
            raise ValueError("classification_metric_required")
        elif any(c.algorithm in {'ordinary_least_squares', 'lasso', 'elastic_net', 'polynomial_ridge',
                                  'bayesian_ridge', 'kernel_ridge', 'gaussian_process'} for c in self.candidates):
            raise ValueError('regression_algorithm_for_classification')
        if self.task == "binary_classification" and self.positive_label is None:
            raise ValueError("positive_label_required")
        if self.task == "multiclass_classification" and self.primary_metric == "average_precision":
            raise ValueError("multiclass_ap_not_supported")
        if self.budget.fits < len(self.candidates) + 1:
            raise ValueError("fit_budget_exceeded")
        if len({c.algorithm for c in self.candidates}) != len(self.candidates):
            raise ValueError("duplicate_algorithm")
        return self

    def confirmable(self):
        # Pydantic models remain editable during review. Revalidate the entire
        # nested payload at the execution boundary, including mutated budgets.
        ExperimentPlan.model_validate_json(self.model_dump_json())
        if self.questions:
            raise ValueError("unanswered_questions")
        return self.digest()

    def digest(self):
        return digest(self.model_dump(mode="json"))


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":"), allow_nan=False).encode()).hexdigest()


class ExplorationPlan(Strict):
    schema_version: Literal[1] = 1
    task: Literal["exploration"] = "exploration"
    dataset_ref: DatasetRef
    goal: str = Field(min_length=1, max_length=2000)
    sample_unit: str = Field(min_length=1, max_length=1000)
    features: list[Feature] = Field(min_length=1, max_length=100)
    algorithm: Literal["kmeans", "pca", "isolation_forest", "gmm", "agglomerative", "dbscan", "spectral",
                       "truncated_svd", "kernel_pca", "fast_ica"]
    components: int = Field(default=2, ge=2, le=20)
    seed: int = Field(default=42, ge=0, le=4294967295)
    budget: Budget = Field(default_factory=Budget)
    questions: list[str] = Field(default_factory=list, max_length=10)
    resource_profile: Literal["local-cpu-development-v1"] = "local-cpu-development-v1"
    density_eps: float | None = Field(default=None, gt=0, le=10, exclude_if=lambda v: v is None)
    min_samples: int | None = Field(default=None, ge=2, le=100, exclude_if=lambda v: v is None)
    linkage: Literal['ward', 'average', 'complete'] | None = Field(default=None, exclude_if=lambda v: v is None)

    @model_validator(mode="after")
    def unique_features(self):
        names = [f.name for f in self.features]
        if len(names) != len(set(names)) or any(n.startswith("__wb_") for n in names):
            raise ValueError("invalid_feature_selection")
        if self.algorithm != 'dbscan' and (self.density_eps is not None or self.min_samples is not None):
            raise ValueError('density_options_require_dbscan')
        if self.algorithm != 'agglomerative' and self.linkage is not None:
            raise ValueError('linkage_requires_agglomerative')
        return self

    def digest(self):
        return digest(self.model_dump(mode="json"))

    def confirmable(self):
        ExplorationPlan.model_validate_json(self.model_dump_json())
        if self.questions:
            raise ValueError("unanswered_questions")
        return self.digest()


def parse_plan(payload):
    value = json.loads(payload) if isinstance(payload, str) else payload
    if value.get('engine') == 'torch':
        from app.workbench.torch.contracts import TorchPlan
        return TorchPlan.model_validate(value)
    return (ExplorationPlan if value.get("task") == "exploration" else ExperimentPlan).model_validate(value)


def execution_plan(plan):
    snapshot = parse_plan(plan.model_dump_json())
    snapshot.confirmable()
    return snapshot
