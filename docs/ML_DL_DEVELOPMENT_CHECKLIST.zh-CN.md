# 机器学习与通用深度学习开发清单

> 2026-10-26更新：本页下方保留原始规划快照，其中“没有torch目录”等描述已过期。当前已有表格PyTorch CPU内核；传统算法扩展、真实计算证据与未上线边界以[算法目录](ML_DL_ALGORITHM_CATALOG.zh-CN.md)及[本次验证记录](ML_ALGORITHM_EXTENSION_20261026.zh-CN.md)为准。原勾选框不因局部实现自动视为全产品验收。

日期：2026-10-15（America/Denver）。这是开发规划，不是已实现或已部署声明。当前仍先收齐M0–M2验收；本文不启动M3/M4训练、不安装GPU依赖、不购买资源、不变更生产。

## 产品目标和当前起点

最终用户从“预测销量、识别工单类别、检查产品图片”等业务任务进入，提交数据和业务口径，由系统检查数据、必要追问、提出可审阅方案，确认后真实执行，最终交付指标、预测、误差解释和可复现包。

当前源码已有Dummy、Ridge、LogisticRegression、DecisionTree、RandomForest，以及KMeans、PCA、IsolationForest；有数据治理、方案确认、隔离任务、预算、租约、报告与归档实现和局部证据。仍有浏览器、无监督容器全链复跑、兼容性等门槛，详见[当前精确交接](ML_REMAINING_20261015.zh-CN.md)。当前没有app/workbench/torch实现目录。原[PyTorch设计](PYTORCH_EXECUTION_DESIGN.zh-CN.md)属于待实施设计。

“通用”定义为统一管理多种受支持任务的数据、模型、训练、评价、预测和导出合同。每种任务单独发布和验收；菜单存在、库可import或模型能返回结果都不足以称支持。系统自身控制任务状态、RBAC、签名、预算、fencing和审计，第三方训练库不承担平台权限。

## 35项开发清单

所有勾选框表示尚待本清单逐项完成验收，不把现有局部代码重新标成全量已完成。编号用于拆任务和追踪证据，不表示一次实验要执行所有算法。

### 共用底座与当前收尾：C01–C06

- [ ] **C01 浏览器业务链**：完成同账号快速组织A/B/A、无权限、数据到期与派生清理，并验证18个试跑任务中的代表闭环。证据含版本/任务ID和页面行为。
- [ ] **C02 运行池与恢复**：解决创建/回收RPC不确定、Windows控制器进程树终止、遗失镜像恢复；有实际取消、资源释放、fencing、预算结算和恢复测试。
- [ ] **C03 完整包冷启动复现**：原件、清洗、实际源码、锁定依赖/镜像、模型和预测全部可取；在干净环境复跑，引用包明确缺失输入。镜像digest存在不等于镜像可获取。
- [ ] **C04 报告与Agent交接**：可见Planner/Reviewer/ReportWriter及人工接管；固定训练/渲染工具如实标注；Excel/Word/PPT完成Office/WPS兼容和视觉验收。
- [ ] **C05 面向业务的向导**：目标卡片、示例、模板下载、数据可用性检查、字段/标签确认、预算、运行进度、失败恢复和结果解释。专业参数收进高级模式。
- [ ] **C06 多模态数据合同**：沿用数据版本与v1行hash，新增文件清单/样本ID、标签版本、shape、实体/时间/近重复关系、许可、用途、RLS和留存传播；不得把图片/文本字节伪装成既有表格合同。

### 传统机器学习补齐：ML01–ML07，对应M4A

- [ ] **ML01 提升树**：先加HistGradientBoosting分类/回归，之后逐个接入扩展树库；共同划分、基线、公平预算及真实测试。
- [ ] **ML02 常见监督算法族**：按任务增加ElasticNet、SVM/SVR、KNN、朴素贝叶斯；明确稀疏/稠密、缩放、概率输出和参数上限，逐个adapter验收。
- [ ] **ML03 探索算法族**：DBSCAN、层次聚类、TruncatedSVD、LOF/OneClassSVM；记录内存/复杂度与是否支持新样本预测，不统一伪造predict接口，不造无标签准确率。
- [ ] **ML04 特征选择与解释**：训练集或fold内特征选择、验证集置换重要性；先固定可靠解释方式，再接可选SHAP；解释不宣称因果。
- [ ] **ML05 有界搜索与CV**：先显式网格/随机搜索，再考虑Optuna；限定trial/fold/时长、逐次记账、取消剪枝、可复现；任何搜索均不能读最终test来选模。
- [ ] **ML06 分类决策与误差**：类别不平衡、概率校准、阈值选择、PR/混淆矩阵及分组误差；校准/阈值仅在训练内部或验证上确定，再冻结并独立test。
- [ ] **ML07 扩展库生命周期**：XGBoost、LightGBM、CatBoost作为候选适配器，逐个核对许可、依赖锁、平台兼容、输入资源合同、发布与撤回；安装不等于全部开放。

### 深度学习首个可交付版本：DL01–DL10，对应M3

- [ ] **DL01 TorchPlan**：任务、template/version、数据/划分/预处理hash、输入/输出shape、loss、训练参数、预算、资源profile、checkpoint和导出策略；修订确认后hash冻结。
- [ ] **DL02 独立PyTorch CPU镜像**：锁定OS/Python/torch及依赖，默认无网络、非root、只读根、无平台密钥，有CPU/RAM/磁盘/时限约束；不塞入Office Worker。
- [ ] **DL03 Dataset/DataLoader**：固定row_id顺序、类别映射、dtype、缺失处理、训练-only预处理；CPU首版num_workers=0，验证/test不shuffle且不丢最后batch。
- [ ] **DL04 三种MLP模板**：回归、二分类、多分类；小型全连接网络，受限隐藏层/宽度/dropout；输出shape与MSE/Huber、BCEWithLogits、CrossEntropy逐项匹配。
- [ ] **DL05 可审计训练循环**：实际epoch、样本加权loss、验证指标、早停、梯度裁剪、Adam/SGD与固定学习率策略；NaN/Inf/OOM/超时有明确失败记录。
- [ ] **DL06 完整checkpoint与恢复**：best/last分离，保存模型、optimizer、scheduler、RNG、epoch、早停状态和数据/代码/环境引用；原子提交，首版仅承诺epoch边界恢复。
- [ ] **DL07 基线与独立test**：与同划分Dummy/线性/树模型比较，验证选最佳epoch后冻结；test不参与早停、超参数或分类阈值选择。报告效果与实际成本。
- [ ] **DL08 前端训练体验**：业务向导、模板解释、输入shape审阅、epoch与验证曲线、资源/取消状态、checkpoint时间线、恢复审阅，错误包含下一步操作。
- [ ] **DL09 新版本预测与完整包**：复用冻结预处理与标签映射、按row_id回连；导出原件、源码、模型、checkpoint、环境、曲线、配置、实际步骤和报告；ONNX仅对已验证模板作为可选产物。
- [ ] **DL10 三个真实纵向验收**：复用01配送耗时、07流失、11质量分级数据，分别跑回归/二分类/多分类；验证取消、epoch中断恢复、独立test、新批预测和干净环境复跑。

### 多任务深度学习扩展：EX01–EX08，对应M4B

- [ ] **EX01 图片分类**：图片目录/清单+标签，可信预训练小型ResNet或MobileNet，先冻结骨干再有限微调；近重复/同物体图片不得跨集合；只对训练增强。
- [ ] **EX02 检测与分割**：先分别支持一个框标注格式和一个掩码格式；torchvision固定检测/分割模板，评价mAP或IoU/Dice，界面展示真实框/掩码与错例。
- [ ] **EX03 文本分类与实体识别**：文本+标签或token标注；TF-IDF/线性基线、可信小型Transformer；固定中文/多语模型、tokenizer及最大长度，文档去重/实体隔离和脱敏。
- [ ] **EX04 序列预测**：实体+规则时间轴+观察窗+未来目标窗；先季节朴素/传统统计或滞后特征基线，再GRU/LSTM/TCN，Transformer另验收；滚动回测，滑窗和标准化不跨时点泄漏。
- [ ] **EX05 推荐**：用户/物品/交互版本、曝光及时间口径、负采样、冷启动；先热门/协同过滤基线，再双塔/神经协同过滤；用Recall@K/NDCG@K及业务复核。
- [ ] **EX06 表征和生成**：先Autoencoder异常检测与重构，再VAE/条件生成；GAN/Diffusion为后续独立模板。定义重构或生成评价、授权及输出复核，不能套分类准确率。
- [ ] **EX07 图学习**：节点/边/特征/标签合同、GCN/GraphSAGE/GAT的受控子集；核对inductive/transductive设置与图划分泄漏；PyG单独依赖镜像。
- [ ] **EX08 强化学习**：先离线可控模拟环境，PPO/DQN模板，明确observation/action/reward/episode/环境版本和步数预算；禁止首版连接真实生产执行器，不用训练reward替代独立评价。

### 运行、服务与高级扩展：OPS01–OPS04

- [ ] **OPS01 GPU资源池**：独立单GPU队列起步，资格测试设备/驱动/CUDA/torch组合、显存预算、取消释放、节点丢失、计费与审计；CPU/GPU不静默互换，不承诺跨设备按位复现。
- [ ] **OPS02 模型注册与服务**：实验产物注册、批准发布、版本路由、可选ONNX推理适配、限流/超时、灰度回滚、撤权/到期后禁止加载和调用；训练完成不自动上线。
- [ ] **OPS03 监控与再训练**：数据漂移、输入质量、真实标签回流、效果下降和成本；触发重新审阅而不是静默自训练；外部MLflow等仅作可选适配，不替换现有租户账本与审计。
- [ ] **OPS04 大模型专项**：有业务需求后单独接入Transformers+PEFT的LoRA/QLoRA模板；与提示词/RAG方案对照，固定模型许可、数据授权、GPU预算和独立评测；不能用MLP验收代替LLM微调验收。归入M4C专项。

## 工具集成决策

| 层 | 首选 | 集成原则 |
|---|---|---|
| 表格传统模型 | 现有scikit-learn | 复用Pipeline/预处理/指标与治理，不另起数据源 |
| 神经网络核心 | PyTorch | M3用显式受控训练循环，便于证明checkpoint、fencing、取消和预算 |
| 高层训练封装 | Lightning，后续可选 | 复用训练能力，但必须符合平台生命周期合同；与HF Trainer分别属于模板内部adapter，不叠成三套调度器 |
| 图片 | torchvision | 受控数据变换/模型/权重registry，不按用户URL现场下载 |
| 文本 | Transformers、Tokenizers，Datasets按需 | 固定模型与tokenizer版本，默认本地可信快照、禁止任意远程代码 |
| 超参数搜索 | 先内置有界搜索，再Optuna | trial/fold受预算和取消控制，剪枝也必须结算 |
| 模型张量文件 | state_dict受控加载；按模板采用safetensors | safetensors用于张量权重，并非完整训练恢复包；optimizer/RNG/数据与环境仍须记录、校验和限额 |
| 展示与跟踪 | 现有实验页/事件/曲线；TensorBoard导出可选 | 不因添加可观测工具复制权限或无授权上传数据 |
| 注册和实验对接 | 先现有实验存储；MLflow后续可选 | 作为adapter，不能绕过租户RBAC、留存、签名及预算账本 |
| 导出推理 | PyTorch原生，ONNX可选 | 必须核对预处理、支持算子、输入输出与数值一致性，导出成功不等于业务可用 |
| 图与强化学习 | PyG、Stable-Baselines3专项 | 独立输入合同、依赖、评价与运行池，不在M3批量安装 |

首版选PyTorch作为一个主要训练后端。TensorFlow/Keras、JAX可在确有需求时通过同样的adapter合同纳入，不先并行维护多套同功能引擎。以上为选型建议，准确版本在对应实施阶段锁定，不代表这些库已安装。

## 统一任务执行方式

业务目标与数据 → 适用检查/必要追问 → 模板推荐及传统基线 → TorchPlan审阅/修订/预算确认 → hash冻结 → 独立训练任务 → 验证选择best checkpoint → 冻结评估 → 独立test → 新版本批量预测 → 误差/解释/报告 → 授权完整包与复跑。

预训练模型分四种产品模式：直接推理、冻结骨干训练任务头、有限微调、小型模板从零训练。每个任务明确支持哪些模式、所需资源和许可。调用外部现成模型的推理API不能标成“本平台已完成训练”。

通用adapter建议固定操作为validate/prepare/build/train/evaluate/predict/export，另附支持能力声明，例如能否resume、能否新样本预测、是否需要GPU。分类/回归、分群、生成、推荐、RL各自有不同评价，不能强制套一个accuracy字段。

平台唯一的worker负责认领、续租、fencing、预算和发布结果；模板内训练器只产生本次任务的受控文件。LLM Planner从注册模板选方案，Reviewer审查标签/时点/泄漏/资源，ReportWriter引用实际结果；固定Python训练器不是Agent。

## 首批M3建议参数与交付顺序

待压测的起始限制：表格100–5000行、预处理后最多128维，隐藏层最多2层、每层最多128单元，batch从16/32/64白名单选择，epoch最多50，并发1；CPU-only独立profile，RAM上限建议1GB、wall time上限建议5分钟。所有限制为提案，资格测试不足则降低或阻断，不当成已能承载的保证。

第一条纵向链只实现回归：配送数据 → Dummy/Ridge基线 → 小MLP → 验证best → 独立test → 60行新批次 → epoch恢复 → 完整包复跑。再扩二分类、多分类。早停依据validation；若MLP不优于树模型或成本更高，报告允许明确建议使用传统模型。

后续以实际业务试用优先级推进图片分类、文本分类和时序；检测/分割、推荐、图、生成、强化学习都属于总体待交付范围，但分别立项验收，不因工具支持而预先勾选。

## 每个任务的统一完成定义

1. 有合法可追溯数据、标签/单位/shape/划分，权限和用途有效。
2. 从页面完成规划、必要追问、确认到真实隔离执行，记录任务ID和资源。
3. 有真实基线、验证选择、适合该任务的独立评估，报告不伪造指标。
4. 取消与崩溃恢复实际回收资源，旧执行者不能发布，预算不漏记。
5. 新批次按稳定样本ID输出，未知类型/版本变化明确拒绝或按确认策略处理。
6. 完整授权包可在干净锁定环境重跑；保留原件、实际源码、操作步骤和环境获取方式。
7. 跨租户、到期、损坏checkpoint、NaN/OOM/磁盘满等负向测试与浏览器业务验收通过。生产上线另验收。

## 官方依据

- [PyTorch训练与复现设计依据](PYTORCH_EXECUTION_DESIGN.zh-CN.md)，本项目M3原始合同。
- [scikit-learn HistGradientBoosting](https://scikit-learn.org/stable/modules/generated/sklearn.ensemble.HistGradientBoostingRegressor.html)。
- [torchvision模型与可信预训练权重](https://docs.pytorch.org/vision/main/models)。
- [Transformers文本分类微调](https://huggingface.co/docs/transformers/tasks/sequence_classification)。项目仍须自行保留独立test，不能照抄教程的数据划分作为平台验收。
- [Lightning Trainer](https://lightning.ai/docs/pytorch/stable/common/trainer)、[Optuna有界搜索与剪枝机制](https://optuna.readthedocs.io/en/stable/tutorial/10_key_features/003_efficient_optimization_algorithms.html)。
- [Safetensors](https://huggingface.co/docs/safetensors/index)、[PyTorch ONNX导出](https://docs.pytorch.org/docs/stable/onnx_export.html)。
- [MLflow Tracking](https://www.mlflow.org/docs/latest/tracking/)、[PyG](https://pytorch-geometric.readthedocs.io/en/stable/get_started/introduction.html)、[Stable-Baselines3 PPO](https://stable-baselines3.readthedocs.io/en/master/modules/ppo.html)、[PEFT LoRA](https://huggingface.co/docs/peft/en/developer_guides/lora)。
