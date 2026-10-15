"""Portable JSON preprocessing state, fitted only on the admitted training rows."""
import math
import statistics

import numpy as np


def numeric(value):
    if isinstance(value, bool):
        raise ValueError('torch_numeric_type')
    number = float(value)
    if not math.isfinite(number):
        raise ValueError('torch_nonfinite_input')
    return number


def fit(rows, plan):
    if not 20 <= len(rows) <= 5000:
        raise ValueError('torch_sample_limit')
    columns = []
    for feature in plan.features:
        if any(feature.name not in row for row in rows):
            raise ValueError('missing_feature')
        observed = [row[feature.name] for row in rows if row[feature.name] is not None]
        if not observed:
            raise ValueError('all_null_training_feature')
        if feature.kind == 'numeric':
            median = statistics.median(numeric(value) for value in observed)
            values = [median if row[feature.name] is None else numeric(row[feature.name]) for row in rows]
            mean = statistics.mean(values)
            scale = statistics.pstdev(values) or 1.0
            columns.append({'name': feature.name, 'kind': 'numeric', 'median': median, 'mean': mean, 'scale': scale})
        else:
            if any(not isinstance(value, str) or len(value) > 1000 for value in observed):
                raise ValueError('torch_category_type_or_size')
            categories = sorted({row[feature.name] for row in rows if row[feature.name] is not None})
            if any(row[feature.name] is None for row in rows):
                categories.append(None)
            columns.append({'name': feature.name, 'kind': 'categorical', 'categories': categories})
    width = sum(1 if col['kind'] == 'numeric' else len(col['categories']) for col in columns)
    if not 1 <= width <= min(plan.budget.encoded_features, 128):
        raise ValueError('torch_encoded_feature_limit')
    return {'columns': columns, 'width': width}


def transform(rows, state):
    if not 1 <= len(rows) <= 5000:
        raise ValueError('torch_sample_limit')
    identifiers = [row.get('__wb_row_id') for row in rows]
    if any(not isinstance(identifier, str) for identifier in identifiers) or len(set(identifiers)) != len(rows):
        raise ValueError('torch_row_identity_invalid')
    values = []
    for row in rows:
        encoded = []
        for col in state['columns']:
            if col['name'] not in row:
                raise ValueError('missing_feature')
            value = row[col['name']]
            if col['kind'] == 'numeric':
                value = col['median'] if value is None else numeric(value)
                encoded.append((value-col['mean'])/col['scale'])
            else:
                if value is not None and (not isinstance(value, str) or len(value) > 1000):
                    raise ValueError('torch_category_type_or_size')
                encoded.extend(float(value == category) for category in col['categories'])
        values.append(encoded)
    result = np.asarray(values, dtype=np.float32)
    if result.shape != (len(rows), state['width']) or not np.isfinite(result).all():
        raise ValueError('torch_tensor_shape_or_finite')
    return result
