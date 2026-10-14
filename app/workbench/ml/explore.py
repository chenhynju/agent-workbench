"""Unlabeled exploration: real internal metrics; no fabricated accuracy."""

import numpy as np
from sklearn.cluster import KMeans
from sklearn.decomposition import PCA
from sklearn.ensemble import IsolationForest
from sklearn.metrics import silhouette_score
from threadpoolctl import threadpool_limits


def explore(values, algorithm, *, seed=42, components=2, return_model=False):
    x = np.asarray(values, dtype=float)
    if x.ndim != 2 or not 20 <= len(x) <= 20000 or not 1 <= x.shape[1] <= 100:
        raise ValueError("exploration_shape_limit")
    if not np.isfinite(x).all():
        raise ValueError("nonfinite_exploration_values")
    if type(components) is not int or not 2 <= components <= min(20, len(x) - 1):
        raise ValueError("component_limit")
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
        else:
            raise ValueError("unknown_exploration_algorithm")
    return (result, model) if return_model else result
