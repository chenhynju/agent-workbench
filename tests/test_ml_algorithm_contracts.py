"""Registry and frozen-v1 compatibility checks; no sklearn dependency or fits."""
import pytest
from pydantic import ValidationError

from app.workbench.ml.contracts import Candidate
from app.workbench.ml.registry import extension_source_hashes, require_registry_pool


def test_legacy_candidate_serialization_is_byte_compatible():
    assert Candidate(algorithm='linear').model_dump_json() == (
        '{"algorithm":"linear","strength":1.0,"max_depth":6,"trees":40,"min_leaf":2}'
    )


@pytest.mark.parametrize('payload', [
    {'algorithm': 'linear', 'neighbors': 5},
    {'algorithm': 'knn', 'neighbors': 32},
    {'algorithm': 'gaussian_process', 'kernel': 'rbf'},
    {'algorithm': 'polynomial_ridge', 'degree': 4},
    {'algorithm': 'svm', 'probability': True},
    {'algorithm': 'user_python'},
])
def test_unbounded_or_mismatched_options_rejected(payload):
    with pytest.raises(ValidationError):
        Candidate.model_validate(payload)


def test_advanced_algorithm_requires_exact_qualified_sources():
    from types import SimpleNamespace
    plan = SimpleNamespace(task='regression', candidates=[Candidate(algorithm='bayesian_ridge')])
    with pytest.raises(ValueError, match='requalified'):
        require_registry_pool(plan, {})
    hashes = extension_source_hashes()
    require_registry_pool(plan, {'source_hashes': hashes})
    with pytest.raises(ValueError, match='requalified'):
        require_registry_pool(plan, {'source_hashes': {**hashes, 'train.py': '0' * 64}})
    plan.candidates = [Candidate(algorithm='linear')]
    require_registry_pool(plan, {})
