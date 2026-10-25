"""Dependency-free algorithm metadata and exact-source qualification fence."""
import hashlib
from pathlib import Path

LEGACY_SUPERVISED = {'linear', 'tree', 'forest'}
LEGACY_EXPLORATION = {'kmeans', 'pca', 'isolation_forest'}
REGISTRY_VERSION = 'controlled-cpu-20261026-v2'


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
        hashes = config.get('source_hashes', {})
        if any(hashes.get(path) != digest for path, digest in extension_source_hashes().items()):
            raise ValueError('algorithm_registry_requires_requalified_cpu_image')
