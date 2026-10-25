"""Unlabeled exploration: real internal metrics; no fabricated accuracy."""

import warnings

import numpy as np
from sklearn.cluster import DBSCAN, AgglomerativeClustering, KMeans, SpectralClustering
from sklearn.decomposition import PCA, FastICA, KernelPCA, TruncatedSVD
from sklearn.ensemble import IsolationForest
from sklearn.exceptions import ConvergenceWarning
from sklearn.metrics import silhouette_score
from sklearn.mixture import GaussianMixture
from threadpoolctl import threadpool_limits


def explore(values, algorithm, *, seed=42, components=2, return_model=False, density_eps=None, min_samples=None, linkage=None):
    x = np.asarray(values, dtype=float)
    if x.ndim != 2 or not 20 <= len(x) <= 20000 or not 1 <= x.shape[1] <= 100:
        raise ValueError("exploration_shape_limit")
    if not np.isfinite(x).all():
        raise ValueError("nonfinite_exploration_values")
    if type(components) is not int or not 2 <= components <= min(20, len(x) - 1):
        raise ValueError("component_limit")
    limits = {'gmm': 2000, 'agglomerative': 1000, 'dbscan': 2000, 'spectral': 500,
              'kernel_pca': 1000, 'fast_ica': 5000, 'truncated_svd': 20000}
    if algorithm in limits and len(x) > limits[algorithm]:
        raise ValueError('exploration_algorithm_resource_limit')
    if density_eps is not None and (isinstance(density_eps, bool) or not np.isfinite(density_eps) or not 0 < density_eps <= 10):
        raise ValueError('invalid_density_eps')
    if min_samples is not None and (type(min_samples) is not int or not 2 <= min_samples <= 100):
        raise ValueError('invalid_density_min_samples')
    if linkage is not None and linkage not in {'ward', 'average', 'complete'}:
        raise ValueError('invalid_cluster_linkage')
    if algorithm != 'dbscan' and (density_eps is not None or min_samples is not None):
        raise ValueError('density_options_require_dbscan')
    if algorithm != 'agglomerative' and linkage is not None:
        raise ValueError('linkage_requires_agglomerative')
    with threadpool_limits(limits=1):
        if algorithm == "kmeans":
            model = KMeans(n_clusters=components, n_init=10, random_state=seed).fit(x)
            unique = len(set(model.labels_))
            result = {"algorithm": algorithm, "labels": model.labels_.tolist(), "inertia": float(model.inertia_),
                    "silhouette": float(silhouette_score(x, model.labels_, sample_size=min(1000, len(x)), random_state=seed)) if 1 < unique < len(x) else None,
                    "meaning": "internal_cluster_structure_not_accuracy"}
        elif algorithm == "pca":
            if components > min(x.shape):
                raise ValueError("pca_dimension_limit")
            model = PCA(n_components=components, svd_solver="full").fit(x)
            if not np.isfinite(model.explained_variance_ratio_).all():
                raise ValueError("pca_constant_input")
            result = {"algorithm": algorithm, "projection": model.transform(x).tolist(),
                    "explained_variance_ratio": model.explained_variance_ratio_.tolist()}
        elif algorithm == "isolation_forest":
            model = IsolationForest(n_estimators=40, random_state=seed, n_jobs=1).fit(x)
            result = {"algorithm": algorithm, "scores": model.score_samples(x).tolist(),
                    "flags": model.predict(x).tolist(), "meaning": "screening_requires_business_review"}
        elif algorithm in {'gmm', 'agglomerative', 'dbscan', 'spectral'}:
            diagnostics = []
            if algorithm == 'gmm':
                model = GaussianMixture(n_components=components, covariance_type='diag', n_init=1,
                                        max_iter=100, reg_covar=1e-6, random_state=seed).fit(x)
                if not model.converged_:
                    raise ValueError('gmm_did_not_converge')
                labels = model.predict(x)
            elif algorithm == 'agglomerative':
                model = AgglomerativeClustering(n_clusters=components, linkage=linkage or 'ward').fit(x)
                labels = model.labels_
            elif algorithm == 'dbscan':
                model = DBSCAN(eps=density_eps if density_eps is not None else .5,
                               min_samples=min_samples if min_samples is not None else 5, n_jobs=1).fit(x)
                labels = model.labels_
            else:
                with warnings.catch_warnings(record=True) as notices:
                    warnings.simplefilter('always', UserWarning)
                    model = SpectralClustering(n_clusters=components, affinity='nearest_neighbors',
                                               n_neighbors=min(10, len(x)-1), assign_labels='kmeans',
                                               n_init=5, random_state=seed, n_jobs=1).fit(x)
                for notice in notices:
                    if 'Graph is not fully connected' in str(notice.message):
                        diagnostics.append('neighbor_graph_disconnected_review_required')
                    else:
                        warnings.warn(notice.message, notice.category)
                labels = model.labels_
            included = labels != -1
            groups = len(set(labels[included]))
            score = float(silhouette_score(x[included], labels[included], sample_size=min(1000, int(included.sum())), random_state=seed)) if 1 < groups < int(included.sum()) else None
            result = {'algorithm': algorithm, 'labels': labels.tolist(), 'cluster_count': groups,
                      'noise_count': int((~included).sum()), 'silhouette': score,
                      'meaning': 'internal_structure_excluding_noise_not_accuracy',
                      'new_sample_prediction': algorithm == 'gmm', 'diagnostics': diagnostics}
            if algorithm == 'gmm':
                result.update(aic=float(model.aic(x)), bic=float(model.bic(x)), converged=True,
                              probabilities=model.predict_proba(x).tolist())
        elif algorithm in {'truncated_svd', 'kernel_pca', 'fast_ica'}:
            if components > x.shape[1]:
                raise ValueError('reduction_dimension_limit')
            if algorithm == 'truncated_svd':
                model = TruncatedSVD(n_components=components, n_iter=7, random_state=seed)
            elif algorithm == 'kernel_pca':
                model = KernelPCA(n_components=components, kernel='rbf', eigen_solver='arpack', random_state=seed)
            else:
                model = FastICA(n_components=components, whiten='unit-variance', max_iter=300, tol=.001, random_state=seed)
            with warnings.catch_warnings():
                warnings.simplefilter('error', ConvergenceWarning)
                try:
                    projected = model.fit_transform(x)
                except ConvergenceWarning as error:
                    raise ValueError('reduction_did_not_converge') from error
            if not np.isfinite(projected).all():
                raise ValueError('nonfinite_reduction')
            result = {'algorithm': algorithm, 'projection': projected.tolist(), 'meaning': 'embedding_not_supervised_accuracy'}
            if algorithm == 'truncated_svd':
                ratio = model.explained_variance_ratio_
                if not np.isfinite(ratio).all():
                    raise ValueError('svd_constant_input')
                result['explained_variance_ratio'] = ratio.tolist()
        else:
            raise ValueError("unknown_exploration_algorithm")
    return (result, model) if return_model else result
