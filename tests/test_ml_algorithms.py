"""Actual bounded fits: independent ML CI only, never the Office worker."""
import numpy as np
import pytest

pytest.importorskip('sklearn')

from app.workbench.ml.contracts import Candidate, ExperimentPlan
from app.workbench.ml.explore import explore
from app.workbench.ml.split import make_split
from app.workbench.ml.train import evaluate, freeze, metrics, predict, select
from tests.test_ml_core import bundles, fixture


@pytest.mark.parametrize('task,algorithm', [
    *[('regression', a) for a in ('ordinary_least_squares', 'lasso', 'elastic_net',
       'polynomial_ridge', 'bayesian_ridge', 'kernel_ridge', 'gaussian_process',
       'svm', 'knn', 'gradient_boosting')],
    *[(task, a) for task in ('binary_classification', 'multiclass_classification')
      for a in ('svm', 'knn', 'gaussian_nb', 'lda', 'qda', 'gradient_boosting')],
])
def test_real_candidates_validation_freeze_independent_test_new_prediction(task, algorithm):
    rows, original = fixture(task)
    # Continuous full-rank features make Gaussian discriminants meaningful.
    rng = np.random.default_rng(42)
    for row, noise in zip(rows, rng.normal(size=(len(rows), 2))):
        row['x'] = str(float(row['x']) + noise[0] * .05)
        row['category'] = str(noise[1])
    payload = original.model_dump(mode='json')
    payload['features'][1]['kind'] = 'numeric'
    payload['candidates'] = [{'algorithm': algorithm}]
    plan = ExperimentPlan.model_validate(payload)
    split = make_split(rows, plan)
    train, validation, test = bundles(rows, split)
    selection = select(train, validation, plan, split['hash'])
    assert selection.fits == 2
    assert np.isfinite(selection.validation[algorithm][plan.primary_metric])
    assert len(selection.validation[algorithm]['errors']) == len(validation)
    frozen = freeze(selection, plan, split)
    score = evaluate(frozen, test, plan, frozen.freeze_hash)
    assert score['sample_count'] == len(test)
    assert np.isfinite(score[plan.primary_metric])
    new = [{'__wb_row_id': 'new:1', 'x': '1.5', 'category': '0.2'}]
    assert predict(frozen, new, plan, [(f.name, f.kind, f.unit) for f in plan.features])[0]['row_id'] == 'new:1'
    if algorithm == 'svm' and task != 'regression':
        assert selection.models['svm'].named_steps['model'].probability is False


@pytest.mark.parametrize('algorithm', ['gmm', 'agglomerative', 'dbscan', 'spectral',
                                     'truncated_svd', 'kernel_pca', 'fast_ica'])
def test_actual_unlabeled_fits_have_honest_metrics(algorithm):
    rng = np.random.default_rng(4)
    # Independent non-Gaussian sources for ICA, separated clouds for clustering.
    x = rng.uniform(-.2, .2, (120, 3)) + np.repeat([0., 3., 6.], 40)[:, None]
    if algorithm == 'fast_ica':
        x = rng.laplace(size=(120, 3)) @ np.array([[1., .2, .1], [.1, 1., .3], [.2, .4, 1.]])
    result, model = explore(x, algorithm, components=3 if algorithm in {'gmm', 'agglomerative', 'spectral'} else 2, return_model=True)
    assert not {'accuracy', 'precision', 'recall', 'f1', 'roc_auc'} & result.keys()
    if 'labels' in result:
        assert len(result['labels']) == len(x)
        assert result['new_sample_prediction'] == (algorithm == 'gmm')
        if algorithm == 'spectral':
            assert 'neighbor_graph_disconnected_review_required' in result['diagnostics']
        if algorithm == 'gmm':
            assert np.allclose(np.sum(result['probabilities'], axis=1), 1.)
            assert len(model.predict(x[:2])) == 2
    else:
        assert np.asarray(result['projection']).shape == (120, 2)
        assert np.isfinite(result['projection']).all()
        assert np.isfinite(model.transform(x[:2])).all()


def test_density_noise_is_not_a_cluster_or_accuracy():
    result = explore(np.arange(90).reshape(30, 3), 'dbscan', density_eps=.001)
    assert result['noise_count'] == 30 and result['cluster_count'] == 0
    assert result['silhouette'] is None


def test_expensive_algorithms_rejected_before_fit():
    rows, plan = fixture()
    plan.candidates = [Candidate(algorithm='gaussian_process')]
    with pytest.raises(ValueError, match='algorithm_specific_resource_limit'):
        select(rows[:501], rows[501:], plan, 'a' * 64)
    with pytest.raises(ValueError, match='resource_limit'):
        explore(np.zeros((501, 3)), 'spectral')


def test_svm_ranking_respects_positive_class_at_index_zero():
    rows, plan = fixture('binary_classification')
    # Positive label sorts before the negative label.
    for row in rows:
        row['target'] = 'a_positive' if float(row['x']) > 5 else 'z_negative'
    plan.positive_label = 'a_positive'
    plan.candidates = [Candidate(algorithm='svm')]
    split = make_split(rows, plan)
    train, validation, _ = bundles(rows, split)
    selection = select(train, validation, plan, split['hash'])
    model = selection.models['svm']
    assert model.classes_.tolist()[0] == 'a_positive'
    assert metrics(model, validation, plan)['average_precision'] > .99


def test_nonconverged_fit_cannot_be_reported_as_success(monkeypatch):
    import warnings

    from sklearn.exceptions import ConvergenceWarning
    from sklearn.svm import SVR

    def unfinished(*args, **kwargs):
        warnings.warn('iteration budget exhausted', ConvergenceWarning)

    monkeypatch.setattr(SVR, 'fit', unfinished)
    rows, plan = fixture()
    plan.candidates = [Candidate(algorithm='svm')]
    split = make_split(rows, plan)
    train, validation, _ = bundles(rows, split)
    with pytest.raises(ValueError, match='did_not_converge'):
        select(train, validation, plan, split['hash'])
