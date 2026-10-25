"""Registry and frozen-v1 compatibility checks; no sklearn dependency or fits."""
import pytest
from pydantic import ValidationError

from app.workbench.ml.contracts import Candidate, ExplorationPlan
from app.workbench.ml.registry import catalog, extension_source_hashes, require_registry_pool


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


def test_catalog_exactly_matches_executable_contracts():
    from typing import get_args
    expected = set(get_args(Candidate.model_fields['algorithm'].annotation)) | set(get_args(ExplorationPlan.model_fields['algorithm'].annotation))
    entries = catalog()
    assert len(entries) == len(expected)
    assert {entry['id'] for entry in entries} == expected


def test_legacy_exploration_payload_omits_new_options():
    plan = ExplorationPlan.model_validate({
        'dataset_ref': {'version_id': 'synthetic', **{name: 'a' * 64 for name in
                        ('logical_hash', 'file_sha256', 'schema_hash', 'governance_hash')}},
        'goal': 'inspect structure', 'sample_unit': 'event', 'algorithm': 'pca',
        'features': [{'name': 'x', 'kind': 'numeric', 'available_at': 'before_prediction', 'privacy': 'public'}],
    })
    assert not {'density_eps', 'min_samples', 'linkage'} & plan.model_dump(mode='json').keys()
    payload = plan.model_dump(mode='json')
    with pytest.raises(ValidationError, match='density_options'):
        ExplorationPlan.model_validate({**payload, 'density_eps': .5})
