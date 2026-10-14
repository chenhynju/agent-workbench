"""Row-ID split manifests; no fitting, no implicit fallbacks."""

import random
from collections import Counter, defaultdict
from datetime import datetime, timedelta

from app.workbench.ml.contracts import digest, execution_plan


def timestamp(value):
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    # Require explicit timezone so Windows/Linux locale cannot alter boundaries.
    if dt.tzinfo is None:
        raise ValueError("time_timezone_required")
    return dt


def make_split(rows, plan):
    plan = execution_plan(plan)
    if not 100 <= len(rows) <= 20000:
        raise ValueError("supervised_sample_limit")
    ids = [r["__wb_row_id"] for r in rows]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate_row_id")
    spec = plan.split
    ordered = sorted(rows, key=lambda r: r["__wb_row_id"])
    labeled = [r for r in ordered if r.get(plan.target) is not None]
    parts = {"train": [], "validation": [], "test": [], "excluded": [],
             "unlabeled": [r["__wb_row_id"] for r in ordered if r.get(plan.target) is None]}
    rng = random.Random(plan.seed)
    if spec.strategy == "random":
        if spec.entity_key and len({r[spec.entity_key] for r in labeled}) != len(labeled):
            raise ValueError("repeated_entities_require_group_split")
        strata = defaultdict(list)
        for row in labeled:
            strata["regression" if plan.task == "regression" else str(row[plan.target])].append(row)
        for key in sorted(strata):
            items = strata[key]
            rng.shuffle(items)
            a, b = int(len(items) * .6), int(len(items) * .8)
            for name, block in zip(("train", "validation", "test"), (items[:a], items[a:b], items[b:])):
                parts[name].extend(r["__wb_row_id"] for r in block)
    elif spec.strategy == "group":
        if any(r.get(spec.entity_key) is None for r in labeled):
            raise ValueError("missing_entity")
        groups = sorted({str(r[spec.entity_key]) for r in labeled})
        rng.shuffle(groups)
        a, b = int(len(groups) * .6), int(len(groups) * .8)
        assignment = {g: name for name, group in zip(("train", "validation", "test"),
                      (groups[:a], groups[a:b], groups[b:])) for g in group}
        for row in labeled:
            parts[assignment[str(row[spec.entity_key])]].append(row["__wb_row_id"])
    else:
        start, end = timestamp(spec.validation_start), timestamp(spec.test_start)
        if start >= end:
            raise ValueError("invalid_temporal_boundaries")
        gap = timedelta(days=spec.gap_days)
        entities = defaultdict(set)
        assignment = {}
        for row in labeled:
            when = timestamp(row[spec.time_key])
            name = ("train" if when < start - gap else "validation" if start <= when < end - gap
                    else "test" if when >= end else "excluded")
            assignment[row["__wb_row_id"]] = name
            if spec.strategy == "temporal_group":
                if row.get(spec.entity_key) is None:
                    raise ValueError("missing_entity")
                if name != "excluded":
                    entities[str(row[spec.entity_key])].add(name)
        conflicts = {entity for entity, names in entities.items() if len(names) > 1}
        for row in labeled:
            name = assignment[row["__wb_row_id"]]
            if spec.strategy == "temporal_group" and str(row[spec.entity_key]) in conflicts:
                name = "excluded"
            parts[name].append(row["__wb_row_id"])
    lookup = {r["__wb_row_id"]: r for r in rows}
    classes = {str(r[plan.target]) for r in labeled} if plan.task != "regression" else set()
    if plan.task == "binary_classification" and (len(classes) != 2 or plan.positive_label not in classes):
        raise ValueError("binary_label_contract")
    if plan.task == "multiclass_classification" and not 3 <= len(classes) <= 50:
        raise ValueError("multiclass_label_contract")
    for name in ("train", "validation", "test"):
        if len(parts[name]) < 20:
            raise ValueError("insufficient_split_samples")
        if classes:
            counts = Counter(str(lookup[i][plan.target]) for i in parts[name])
            if any(counts[c] < 5 for c in classes):
                raise ValueError("insufficient_split_class_support")
    manifest = {"schema_version": 1, "dataset_ref": plan.dataset_ref.model_dump(),
                "plan_hash": plan.digest(), "policy": spec.model_dump(), "seed": plan.seed,
                "parts": {k: sorted(v) for k, v in parts.items()},
                "excluded_reason": "boundary_gap_or_entity_crossing"}
    manifest["hash"] = digest(manifest)
    return manifest
