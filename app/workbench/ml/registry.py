"""Dependency-free algorithm metadata and exact-source qualification fence."""
import hashlib
from pathlib import Path

LEGACY_SUPERVISED = {'linear', 'tree', 'forest'}
LEGACY_EXPLORATION = {'kmeans', 'pca', 'isolation_forest'}
REGISTRY_VERSION = 'controlled-cpu-20261026-v2'

# This is the executable whitelist, not a list of future library integrations.
ALGORITHMS = [
    ('linear', 'Ridge回归 / Logistic分类', 'both'),
    ('tree', '决策树', 'both'), ('forest', '随机森林', 'both'),
    ('ordinary_least_squares', '多元线性回归（OLS）', 'regression'),
    ('lasso', 'Lasso回归', 'regression'), ('elastic_net', 'ElasticNet回归', 'regression'),
    ('polynomial_ridge', '多项式岭回归', 'regression'),
    ('bayesian_ridge', '贝叶斯岭回归', 'regression'),
    ('kernel_ridge', '核岭回归', 'regression'), ('gaussian_process', '高斯过程回归', 'regression'),
    ('svm', '支持向量机 SVM / SVR', 'both'), ('knn', 'K最近邻', 'both'),
    ('gaussian_nb', '高斯朴素贝叶斯', 'classification'),
    ('lda', '线性高斯判别 LDA', 'classification'), ('qda', '二次高斯判别 QDA', 'classification'),
    ('gradient_boosting', '直方图梯度提升树', 'both'),
    ('kmeans', 'K均值聚类', 'exploration'), ('pca', '主成分分析 PCA', 'exploration'),
    ('isolation_forest', 'IsolationForest异常筛查', 'exploration'),
    ('gmm', '高斯混合模型（EM）', 'exploration'), ('agglomerative', '凝聚层次聚类', 'exploration'),
    ('dbscan', '密度聚类 DBSCAN', 'exploration'), ('spectral', '谱聚类', 'exploration'),
    ('truncated_svd', '截断奇异值分解', 'exploration'), ('kernel_pca', '核主成分分析', 'exploration'),
    ('fast_ica', '独立成分分析 FastICA', 'exploration'),
]


def catalog():
    return [{'id': identifier, 'label': label, 'task': task,
             'requires_requalification': identifier not in LEGACY_SUPERVISED | LEGACY_EXPLORATION}
            for identifier, label, task in ALGORITHMS]


def pool_matches_registry(config):
    hashes = config.get('source_hashes', {})
    return all(hashes.get(name) == checksum for name, checksum in extension_source_hashes().items())


def requires_extension(plan):
    if plan.task == 'exploration':
        return plan.algorithm not in LEGACY_EXPLORATION
    return any(candidate.algorithm not in LEGACY_SUPERVISED for candidate in plan.candidates)


def extension_source_hashes():
    root = Path(__file__).resolve().parents[3]
    names = ('contracts.py', 'train.py', 'explore.py', 'registry.py', 'entrypoint.py')
    return {name: hashlib.sha256((root/'app/workbench/ml'/name).read_bytes()).hexdigest() for name in names}


def require_registry_pool(plan, config):
    if requires_extension(plan):
        if not pool_matches_registry(config):
            raise ValueError('algorithm_registry_requires_requalified_cpu_image')
