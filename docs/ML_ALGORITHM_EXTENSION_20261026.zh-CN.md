# 2026-10-26 算法扩展实施与验证

后续全覆盖复测已完成：提交`2926bff`，ML独立离线容器98通过（含41/41合法算法×任务组合）、Torch33通过、主回归164通过/24跳过；见[完整逐项报告](ML_DL_FULL_COVERAGE_TEST_20261026.zh-CN.md)。每个监督候选都自然胜出并冻结，补足之前“可能冻结Dummy”的验收不足；生产/浏览器/完整包边界仍保留。

最终代码提交`cb0f2b9`，[CI 40242421802](https://github.com/chenhynju/agent-workbench/actions/runs/40242421802)三作业全部成功，完整日志已读取并保存至`.test-runs/ml-algorithms-ci-cb0f2b9-20261026.log`：主回归**164 passed / 23 skipped（23.29秒）**，独立ML **57 passed（4.13秒，无warning）**，隔离Torch **30 passed / 1 warning（5.10秒）**。新增资格拒绝测试证明：不匹配镜像在packet写入前失败，任务表与CPU账本均无预占记录。本地Nest数据回归6通过、治理8通过。以下首次CI记录保留为变更历史。

## 已实现

传统ML受控白名单扩至16个监督算法标识、10个探索标识；监督标识按任务映射回归/分类实现。新增OLS、Lasso、ElasticNet、多项式Ridge、BayesianRidge、KernelRidge、GPR、SVM/SVR、KNN、GaussianNB、LDA/QDA、HistGradientBoosting，以及GMM、凝聚层次、DBSCAN、谱聚类、TruncatedSVD、KernelPCA、FastICA。完整任务、参数和限制见[算法目录](ML_DL_ALGORITHM_CATALOG.zh-CN.md)。没有新增依赖或升级锁。

兼容旧v1：新增参数为空时从序列化中省略；旧Candidate JSON字段与顺序保持不变。任务/算法不匹配、错用高级参数、超预算与未收敛有明确拒绝。SVC禁止隐式概率CV，AP按正类排序方向计算。

运行控制：新算法执行前验证计算镜像源码hash，拒绝未重新认证的旧CPU池；校验发生在执行packet持久化与预算预占之前。注册目录接口`GET /experiments/capabilities`不导入sklearn，返回算法列表与扩展池资格。实验页按任务筛选，监督候选1–3个，另加Dummy；未验证的扩展算法禁选。DBSCAN/层次/谱聚类明确只对本批次运行。

质量诊断：谱聚类近邻图不连通写入`diagnostics`，供报告/审阅解释，不隐藏成“分群成功即可靠”。所有聚类均不产生准确率。

## 已取得证据

提交`75241be`，[独立CI 40242014023](https://github.com/chenhynju/agent-workbench/actions/runs/40242014023)三作业成功，已读取完整日志：

| 检查 | 命令 / 环境 | 结果 |
|---|---|---|
| 实际传统计算 | 独立Linux ML环境，`pytest -q tests/test_ml_core.py tests/test_ml_algorithms.py tests/test_ml_entrypoint.py` | 57 passed，3.64秒；谱聚类图不连通1 warning，后续已改为结果诊断 |
| PyTorch实际训练恢复 | 独立只读、无网络、1CPU/1GiB容器 | 30 passed，5.06秒；joblib降为串行1 warning，未削弱隔离 |
| 主Python回归 | 不安装sklearn/Torch的Office环境，`pytest -q` | 160 passed、23 skipped，21.72秒 |
| 本地控制合同/账本/Torch合同 | `.venv/Scripts/python -m pytest -q tests/test_ml_algorithm_contracts.py tests/test_ml_jobs.py tests/test_torch_contracts.py` | 39 passed，4.63秒；不执行训练 |
| 静态检查 | `.venv/Scripts/python -m ruff check .`、`pnpm lint`（console） | 通过 |
| Next隔离构建 | `pwsh -NoProfile -File scripts/verify-next-isolated.ps1` | 通过；独立目录`ml-web-build-39bdf93794f54e06a457ab8ad843f365` |

日志：`.test-runs/ml-algorithms-ci-final-20261026.log`、`.test-runs/ml-algorithms-next-build-20261026.log`。测试覆盖真实每个新候选的验证指标、验证选中模型冻结/独立test/新批预测，固定执行入口新增OLS/多项式/GMM/DBSCAN/SVD，正类排序方向、未收敛拒绝、资源上限、无标签指标。候选可能输给Dummy；测试不宣称所有候选效果合格。

## 尚未完成 / 上线门槛

1. 本次控制目录/实验页尚未生产部署；生产训练保持禁用。需要以最终源码重新构建、隔离验证CPU镜像，不能直接沿用旧资格。
2. 浏览器完整业务链和新增控件交互尚未验收。Next构建与API计算不能替代该证据。
3. 新算法归档、干净完整包复跑及Excel/Word/PPT报告逐族验收尚未扩展完毕；原有局部证据不自动覆盖新增算法。探索新样本公开预测未实现，禁止给层次/密度/谱聚类伪造通用predict。
4. 概率校准、阈值调优、业务公平性、置信/预测区间、CV与自动超参搜索尚未交付。GPR/BayesianRidge当前仅报告点预测。
5. DL保持现有表格MLP核心；公开调度/UI与多模态模板是后续开发，未集成CNN、RNN或Transformer。下一步按[目录中的DL路线](ML_DL_ALGORITHM_CATALOG.zh-CN.md)逐模板验收。
6. 数据用途守卫现网旧代码与留存schema缺失仍按[数据接口审计](DATA_ANALYSIS_DATASETS_API_TEST_REPORT_20261026.zh-CN.md)跟踪，不能因本次算法CI通过标为修复上线。

新增诊断、目录一致性及预算前拒绝验证的最终提交CI见本文顶部；生产门槛没有因此自动关闭。
