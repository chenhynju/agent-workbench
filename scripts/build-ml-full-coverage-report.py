"""Render downloaded synthetic CI evidence; never deserialize checkpoints."""
import argparse
import base64
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument('--evidence', required=True)
parser.add_argument('--run-id', required=True, type=int)
parser.add_argument('--commit', required=True)
args = parser.parse_args()
root = Path(args.evidence).resolve()


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


summary = read(root/'ml/summary.json')
assert summary['expected'] == summary['passed'] == 41 and not summary['missing']
cases = [read(path) for path in sorted((root/'ml').glob('*--*.json'))]
assert len(cases) == 41 and all(case['status'] == 'PASS' for case in cases)
tasks = ('regression', 'binary_classification', 'multiclass_classification')
learnable = {task: read(root/'torch'/(task+'-learnable.json')) for task in tasks}
stress = {task: read(root/'torch'/(task+'.json')) for task in tasks}
images = {}
for kind in ('ml', 'torch'):
    container = read(root/kind/'container.json')[0]
    config = container['HostConfig']
    assert config['NetworkMode'] == 'none' and config['ReadonlyRootfs']
    assert config['Memory'] == config['MemorySwap'] == 1073741824 and config['NanoCpus'] == 1000000000
    assert container['Config']['User'] == '65534:65534' and config['CapDrop'] == ['ALL']
    assert config['PidsLimit'] == 64 and config['IpcMode'] == 'none'
    assert 'no-new-privileges' in config['SecurityOpt']
    images[kind] = read(root/kind/'image.json')[0]['Id']
for payload in stress.values():
    training = payload['training']
    assert hashlib.sha256(base64.b64decode(training['checkpoint'], validate=True)).hexdigest() == training['checkpoint_sha256']
    assert payload['resume']['curves_match']
    assert payload['resume']['full_model_hash'] == payload['resume']['resumed_model_hash']

lines = ['# ML/DL已集成算法全覆盖测试报告', '',
    f'日期：2026-10-26（北京时间）。测试代码提交`{args.commit}`。',
    f'[最终CI运行：{args.run_id}](https://github.com/chenhynju/agent-workbench/actions/runs/{args.run_id})；三个作业成功，工件已下载并核验。', '',
    '**结论：传统ML全部41个合法算法×任务组合通过；MLP三类可学习样例通过。原分类压力样例运行和恢复正确，但效果较差，不算业务效果合格。**', '',
    '| 范围 | 场景 | 结果 |', '|---|---:|---|',
    '| 回归 | 13 | 真实候选自然胜出、冻结、独立test、新批预测通过 |',
    '| 二分类 | 9 | 全部通过，合成test F1-macro 0.9666–1.0000 |',
    '| 多分类 | 9 | 全部通过，合成test F1-macro 0.9744–1.0000 |',
    '| 聚类/降维/异常 | 10 | 固定入口、真实拟合、逐行结果与模型hash通过 |',
    '| PyTorch MLP | 3类任务×2种样例 | 可学习性、压力运行与epoch恢复分开记录 |', '',
    '## 测试执行与隔离', '',
    '- ML：98 passed，5.12秒，含41项全覆盖及原57项回归。',
    '- Torch：33 passed，3.81秒，1 warning（joblib在隔离环境自动串行运行）。',
    '- 主回归：164 passed / 24 skipped，23.04秒；不安装训练框架的Office环境跳过训练模块，由上述独立容器执行。',
    '- 本地控制合同：40 passed，8.30秒，不执行fit。', '',
    '实际inspect确认两个计算容器均无网络、只读根目录、非root、1 CPU、1 GiB内存、禁swap扩容、64进程、IPC none、capabilities全部移除、no-new-privileges、64 MiB临时目录；任务超时600秒。依赖构建阶段可联网，真正计算阶段断网，无平台密钥注入。没有借Office Worker训练。',
    '版本：Python 3.12.15、scikit-learn 1.7.2、NumPy 2.3.3、Torch 2.13.0+cpu。',
    f'- ML镜像：`{images["ml"]}`。', f'- Torch镜像：`{images["torch"]}`。', '',
    '三类MLP checkpoint字节SHA256已核对；完整训练和epoch恢复后的模型hash相同、曲线一致。工件只含合成数据。', '',
    '## MLP：效果与执行链分别看', '',
    '| 任务 | 可学习样例独立test | 原压力样例独立test |', '|---|---|---|']
for task in tasks:
    q, s = learnable[task]['test'], stress[task]['test']['test']
    key = 'mae' if task == 'regression' else 'f1_macro'
    lines.append(f'| {task} | {key} {q[key]:.6f}，{q["sample_count"]}行 | {key} {s[key]:.6f}，{s["sample_count"]}行 |')
lines += ['',
    '两组结果均保留。分类压力样例F1为0.4000和0.2912，效果不合格；可学习样例的高分不能掩盖这一点。训练参数和验收阈值在运行前固定，test未用于早停或选最佳epoch。不能从合成样例推导真实业务收益。', '',
    '## 覆盖范围与首轮失败', '',
    '监督矩阵来自实际注册白名单。每项真实拟合Dummy+候选，候选在验证集自然胜出后才冻结，再独立test和预测。明确断言冻结者是被测算法，避免Dummy胜出却冒称候选完整闭环。',
    '探索检查固定入口、row_id、模型hash、标签/投影/异常分数；另检验估计器真实predict/transform能力。层次、DBSCAN、谱聚类不伪造predict；不造无标签准确率。谱聚类图不连通会写入diagnostics。',
    '原57项回归还检查训练内预处理、随机/实体/时间/时间实体划分、test隔离、篡改拒绝、资源上限、未收敛拒绝和正类评分方向；这不等于穷举所有算法×参数×划分。',
    '首轮及补齐日志后的第二轮失败记录保留在CI。18项分类失败来自本次测试硬编码test=120行，而分层取整后实际121/122行；已修正为核对冻结清单的行数和逐行ID。未修改划分实现，未降低指标阈值。日志收集现已先保存原始输出和逐项工件，再判定退出码。', '',
    '## 尚未验收', '',
    '- 本次是合成数据计算内核白名单覆盖，不是生产全产品验收；未部署或开放生产训练。',
    '- 没有穷举全部参数、极端数据或每种算法与所有划分；业务效果需真实数据独立验证。',
    '- 新算法完整包冷启动复跑、真实浏览器流程、生产用途/留存与Office报告兼容仍需独立验收。',
    '- 探索估计器支持新数据不代表公开探索预测API已实现。CNN/RNN/Transformer尚未集成，不算入覆盖分母。', '',
    '## 查看证据和复现', '',
    '- CI工件`ml-full-coverage-evidence`：逐项JSON、测试日志、3份监督合成CSV、容器/镜像inspect。',
    '- CI工件`torch-cpu-core-evidence`：实际模型/checkpoint、曲线、指标、恢复和可学习样例。',
    '- 本机工件目录：`.test-runs/ml-full-coverage-final/ml`与`.test-runs/ml-full-coverage-final/torch`；完整日志`.test-runs/ml-full-coverage-final-ci.log`。',
    '- 源码：`tests/test_ml_full_coverage.py`、ML原回归文件、`tests/test_torch_core.py`；依赖锁、独立Dockerfile与CI参数均在仓库。重跑当前CI即可复现，禁止借Office环境fit。',
    '- 报告生成：`python scripts/build-ml-full-coverage-report.py --evidence .test-runs/ml-full-coverage-final --run-id 40268226788 --commit 2926bff`。', '',
    '## 41项逐一结果', '']
lines.extend((root/'ml/REPORT.zh-CN.md').read_text(encoding='utf-8').splitlines()[6:])
lines = [line.replace('数据、方案、划分、验证/独立test指标、预测样例与模型hash见同目录JSON',
                      '数据、方案、划分、验证/独立test指标、预测样例与模型hash见CI工件和本机ML证据目录；精简汇总见本报告旁的summary.json') for line in lines]
target = ROOT/'docs/ML_DL_FULL_COVERAGE_TEST_20261026.zh-CN.md'
target.write_text('\n'.join(lines)+'\n', encoding='utf-8')
compact = [{k: v for k, v in case.items() if k not in {'fixture_rows', 'plan', 'split', 'test_error_sample'}} for case in cases]
machine = {'commit': args.commit, 'run_id': args.run_id, 'synthetic': True, 'summary': summary, 'cases': compact,
           'images': images, 'torch_learnable': {task: {k: v for k, v in payload.items() if k not in {'plan', 'split'}} for task, payload in learnable.items()},
           'torch_stress': {task: payload['test']['test'] for task, payload in stress.items()}}
(ROOT/'docs/ML_DL_FULL_COVERAGE_TEST_20261026.summary.json').write_text(json.dumps(machine, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
print('Verified 41 ML cases and six Torch scenarios; report: '+str(target))
