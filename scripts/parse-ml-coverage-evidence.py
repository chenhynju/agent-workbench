"""Verify all registry cases and render synthetic evidence without loading models."""
import base64
import csv
import gzip
import hashlib
import io
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.workbench.ml.registry import REGISTRY_VERSION, catalog

source, destination = Path(sys.argv[1]), Path(sys.argv[2])
destination.mkdir(parents=True, exist_ok=True)
tasks = ['regression', 'binary_classification', 'multiclass_classification']
expected = {f'{task}--{item["id"]}' for item in catalog() for task in tasks
            if item['task'] == 'both' or item['task'] == ('regression' if task == 'regression' else 'classification')}
expected |= {f'exploration--{item["id"]}' for item in catalog() if item['task'] == 'exploration'}
cases, log = {}, []
for line in source.read_text(encoding='utf-8').splitlines():
    if 'ML_COVERAGE_V1:' not in line:
        log.append(line)
        continue
    encoded = line.partition('ML_COVERAGE_V1:')[2].strip()
    if len(encoded) > 1_000_000:
        raise ValueError('coverage_encoded_limit')
    with gzip.GzipFile(fileobj=io.BytesIO(base64.b64decode(encoded, validate=True))) as stream:
        content = stream.read(2_000_001)
    if len(content) > 2_000_000:
        raise ValueError('coverage_expanded_limit')
    payload = json.loads(content)
    key = payload['case']
    if key not in expected or key in cases or payload['synthetic'] is not True or payload['status'] != 'PASS':
        raise ValueError('invalid_coverage_case')
    cases[key] = payload
    (destination / (key + '.json')).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
    log.append('Verified algorithm evidence: ' + key)
(destination / 'tests.log').write_text('\n'.join(log) + '\n', encoding='utf-8')
missing = sorted(expected - cases.keys())
summary = {'registry': REGISTRY_VERSION, 'expected': len(expected), 'passed': len(cases), 'missing': missing,
           'scope': 'synthetic offline compute; not production, browser, or business effectiveness acceptance'}
(destination / 'summary.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')
if missing:
    raise ValueError('coverage_incomplete:' + ','.join(missing))
for task in tasks:
    rows = cases[f'{task}--linear']['fixture_rows']
    checksum = hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()
    assert all(case['dataset_sha256'] == checksum for case in cases.values() if case['task'] == task)
    with (destination / (task + '-synthetic.csv')).open('w', newline='', encoding='utf-8-sig') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
lines = ['# 集成算法全覆盖计算测试', '', f'算法注册表：`{REGISTRY_VERSION}`。全部 **{len(expected)} / {len(expected)}** 合法算法×任务组合通过。',
         '', '合成数据、离线独立CPU容器。证明执行链和计算正确性，不证明生产部署或真实业务效果。',
         '', '| 任务 | 算法 | 测试集结果 | 冻结模型 | 新数据操作 |', '|---|---|---|---|---|']
for key, case in sorted(cases.items()):
    task, algorithm = case['task'], case['algorithm']
    if task == 'exploration':
        result = case['result']
        metric = json.dumps(result, ensure_ascii=False, separators=(',', ':'))
        selected, operation = algorithm, case['estimator_new_data_operation'] + '（估计器；公开探索预测未实现）'
    else:
        result = case['test']
        metric = ('MAE %.6f / RMSE %.6f / R² %s' % (result['mae'], result['rmse'], result['r2'])) if task == 'regression' else 'F1-macro %.6f' % result['f1_macro']
        selected, operation = case['selected'], '固定协议新批预测通过'
    lines.append(f'| {task} | {algorithm} | {metric} | {selected} | {operation} |')
lines += ['', '数据、方案、划分、验证/独立test指标、预测样例与模型hash见同目录JSON；每类监督任务使用相同数据，并独立按预声明方案执行。',
          '探索方法没有无标签准确率；transductive方法不伪造predict。MLP三类任务及恢复证据由独立torch工件提供。']
(destination / 'REPORT.zh-CN.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
print(json.dumps(summary))
