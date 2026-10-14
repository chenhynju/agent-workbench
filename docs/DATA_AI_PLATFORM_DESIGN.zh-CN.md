# 一站式数据与AI平台：增量详细设计

版本2.0，2026-10-13。状态：拟实施设计；无新增训练实现/生产验收声明。上位需求见[增量需求合同](DATA_AI_PLATFORM_REQUIREMENTS.zh-CN.md)，M0–M3具体合同见[ML交接](ML_IMPLEMENTATION_HANDOFF.zh-CN.md)。

## 1. 当前证据与架构

本次读取README、console/AGENTS.md、现有Agent覆盖文档，并检查`app/workbench/data/{api,schema,workflow}.py`与`app/graph.py`、`app/telemetry.py`符号和发布代码。现有清洗工作流发布`dataset.json`，登记`wb_dataset_versions`的来源run、tenant/owner、content_hash及manifest；数据API具有计划修订/确认。既有调研图具有planner/writer/reviewer；不表示数据/ML已经具有这些角色。当前目录不是Git仓库，不能用git status证明文件无改动；后续编辑必须按实际文件保存已有工作。本次未核查生产。

保留Next界面、Nest身份/RBAC/模型路由、FastAPI数据与实验控制、LangGraph持久化控制流、PG元数据和独立job执行。新增统一资源导航与来源链；不再复制一套身份、用量或数据清洗系统。

```mermaid
flowchart LR
  U[上传原件] --> C[既有清洗与分析]
  C --> V[授权数据版本与治理]
  V --> E[自然语言实验与审阅]
  E --> J[独立受控训练池]
  J --> F[选择冻结与独立测试]
  F --> P[新版本批量预测]
  F --> A[原件脚本步骤实验存档]
  P --> R[分析与Excel Word PPT报告]
  A --> R
  K[授权字典 RAG与规则] --> E
```

治理策略、权限、预算及删除检查由服务端执行，不让LLM裁定授权。

## 2. 数据分析与治理联动

### 2.1 资源关系

AssetVersion→CleaningRun/PlanRevision→DatasetVersion→SchemaVersion/QualityAssessment→ExperimentPlanRevision→Experiment→ModelVersion→PredictionRun→ReportRun/ArchiveVersion。每条edge记录tenant、source/target类型和ID、输入输出hash、actor、request_id、产生时间与转换类型。使用已有asset/run/output ID，不能将ID误作文件路径。

原件不可变保存，清洗不覆盖原件；原始与清洗版本分别引用字节hash。schema与logical_hash独立绑定；v1行hash算法沿用交接文档，不静默变更。多文件输入全部登记；统计拟合历史不明时阻断严谨训练并提示重建。数据版本失效向模型/预测/报告与缓存传播，留存审计不等于保留可下载数据。

### 2.2 治理功能

| 对象 | 规则与行为 | 界面/验收 |
| --- | --- | --- |
| 字典 | 名称、逻辑类型、单位、时区、业务口径、敏感级、available_at、标签定义，版本化 | 数据详情显示版本；改单位使旧计划失效 |
| 质量 | 非空/范围/唯一/格式/跨字段规则；warning/block两级；记录命中row_id与比例 | 可复核质量报告；用户审阅建议生成新清洗计划，不自动删行 |
| 血缘 | 文件→列/行→清洗→split→模型→预测→报告；大数据用受控引用 | 点预测行可回到来源，不跨租户 |
| 用途授权 | 查看、训练、发送profile给LLM、导出原件/模型、下载分别控制 | 仅可下载不代表可训练；管理员中止不自动获原件读取权 |
| 留存 | 到期拒绝新用途；中止任务；清理派生成果与缓存；备份按周期清理 | 删除任务与回执、失败重试、外部已导出副本边界可见 |
| 规则治理 | 建议→审阅→版本发布→回退；规则变更不修改历史实验 | 保存revision及批准摘要；回退只影响新任务 |

首版治理以已有文件数据为入口；后续只读连接器必须登记来源许可、凭据引用、快照一致性与删除策略，不开放任意SQL或服务器路径。

### 2.3 报告联动

实验“生成分析报告”创建独立ReportRun，绑定已发布results/artifact hash与report_plan_hash。既有pandas/图表/Excel/Word/PPT工具读取授权结构化结果，不能重新计算不同模型或把LLM数字当指标。图表关联metric_id、split及样本量；候选失败/无基线改善必须进入报告。报告失败不改模型终态。Excel/PPT交付仍需WPS与Microsoft双环境验收。预测结果可作为新的派生数据版本再分析；预测标签不得冒充人工真实标签进行自训练。

## 3. 算法目录与发布规则

下表是总体交付目录，均为计划。每个逗号分隔条目登记独立registry ID；跨分类/回归的变体分别登记支持任务。使用官方库提供的实现或固定模板，具体库版本在实现时锁定。

### 3.1 传统学习11个族

| 族ID | 常见算法/处理 | 库与阶段 | 适用约束 |
| --- | --- | --- | --- |
| S01 线性/广义线性 | LinearRegression、Ridge、Lasso、ElasticNet、LogisticRegression、PoissonRegressor | sklearn，Ridge/Logistic M1，其余M4A | Poisson目标非负；单位/正则与收敛可见 |
| S02 树与集成 | DecisionTree、RandomForest、ExtraTrees、AdaBoost、GradientBoosting、HistGradientBoosting | sklearn，树/RF M1，其余M4A | 每任务变体；树数/深度/内存受限 |
| S03 支持向量机 | SVC/SVR、LinearSVC/LinearSVR | sklearn，M4A | kernel任务复杂度限制；概率不是所有实现都有 |
| S04 近邻 | KNeighborsClassifier/Regressor、NearestNeighbors | sklearn，M4A | 高维/样本量/预测成本前检；距离与缩放冻结 |
| S05 概率/判别 | GaussianNB、MultinomialNB、BernoulliNB、LDA、QDA | sklearn，M4A | 非负/二值输入合同、奇异协方差处理 |
| S06 聚类 | KMeans、MiniBatchKMeans、DBSCAN、OPTICS、Agglomerative、GaussianMixture、SpectralClustering | sklearn，KMeans M2，其余M4A | 密度噪声标签；Spectral内存限制；非全部支持新样本predict |
| S07 降维/分解 | PCA、TruncatedSVD、NMF、FastICA、t-SNE、UMAP | sklearn，PCA M2；UMAP经扩展umap-learn，其余M4A | NMF非负；t-SNE偏可视化，不承诺批量transform；新样本能力按adapter |
| S08 异常 | IsolationForest、LocalOutlierFactor、OneClassSVM | sklearn，IF M2，其余M4A | LOF训练异常/novelty区分；无标签仅筛查 |
| S09 特征/选择 | SimpleImputer、Standard/Robust/MinMaxScaler、OneHot/OrdinalEncoder、VarianceThreshold、SelectKBest、RFE、SelectFromModel | sklearn，基础M1，其余M4A | 全部拟合放训练/fold；限制输出维度与fit次数 |
| S10 组合/校准 | Voting、Stacking、Bagging、CalibratedClassifierCV | sklearn，M4A | 基学习器白名单；OOF不泄漏；额外fit逐次计费 |
| S11 专项常用扩展 | XGBoost、LightGBM、CatBoost；ARIMA/SARIMA/ETS；Apriori/FP-growth | 扩展xgboost/lightgbm/catboost、statsmodels、mlxtend，M4A | 时序滚动回测/季节基线；关联规则支持度/置信度/lift，不造预测准确率 |

新增任务枚举forecasting/association需ExperimentPlan新schema版本，不能将新任务塞入旧枚举。校准/组合为受控pipeline步骤或候选，不在test上校准。t-SNE/关联规则是分析产物，不强制提供预测按钮。S09是预处理族，不计作监督候选模型；报告同时分别呈现模型与处理覆盖率。

### 3.2 深度学习8个族

| 族ID | 固定模板目录 | 阶段/输入与验收 |
| --- | --- | --- |
| T01 表格前馈 | MLP分类/回归、embedding类别MLP | M3基础，embedding M4B；明确shape/dtype、类映射、传统基线 |
| T02 卷积视觉 | 小CNN、ResNet迁移、U-Net分割 | M4B；图片manifest、许可/标签、增强train-only、准确率/F1或IoU/Dice |
| T03 序列网络 | RNN、LSTM、GRU、TCN | M4B；实体时间窗口、不跨区、掩码/长度、朴素时间基线 |
| T04 注意力 | 小Transformer encoder、预训练文本分类adapter | M4B；tokenizer/model版本、截断策略、实体/文本去重、许可/禁止远程代码 |
| T05 表示/生成 | Autoencoder、VAE、教学GAN | M4B；重建/表示与生成评估分开；生成质量不以分类accuracy代替 |
| T06 推荐 | 矩阵分解/BPR、双塔 | M4B；用户物品索引、负采样、时间/用户隔离、Recall/NDCG@k与热门基线 |
| T07 图学习 | GCN、GraphSAGE | M4B；经torch-geometric扩展；节点/边快照、inductive/transductive明示 |
| T08 强化学习 | DQN、PPO受控仿真模板 | M4B；Gymnasium经扩展；固定环境/seed、episode回报和多seed评估，禁生产动作 |

PyTorch提供训练算子和模块，目录中的推荐、GAN、RL并非都由torch内置高层算法提供；固定平台模板和经审核扩展adapter承担实际实现。上述域扩展整体获需求纳入，资源不足时标blocked/not_available，不能称已支持。GPU模板只在指定已验收profile启用；预训练权重预置到受控镜像/只读存储，不允许job运行时任意联网下载。

### 3.3 注册与扩展合同

AlgorithmSpec至少包含id/library/version/code_digest/image_digest/task_types/input_schema/output_schema/params_schema、fit/transform/predict/proba能力、稀疏/dense、确定性/恢复范围、预算估算、license、golden_suite与支持profile。严格拒绝未知kwargs、构造器路径、callback与动态import。

Adapter固定入口：validate(plan,data_profile)→cost_estimate→fit(train,validation,context)→evaluate(frozen_model,eval_bundle)→predict(model,new_bundle)→export(execution_manifest)。context不含平台密钥/DB连接；validation仅用于确认允许的早停/选择，不可包含test。不能predict的adapter返回不支持能力，界面据此隐藏并由后端拒绝。

扩展流程：提交源码/锁/许可与manifest→离线构建→资源/安全/任务合同/独立复跑验证→审阅发布→组织授权启用→灰度→撤回/回退。用户可选择已发布版本，不从聊天里pip install；上传算法源码属于管理员审核构建，不进入线上自由执行入口。兼容矩阵绑定Python/sklearn/torch/OS/CPU或CUDA/profile；版本变更新ID/版本和镜像，历史实验冻结旧digest。撤回阻断新准入；运行任务按风险决定终止，已发布历史成果仍保留授权与风险标记。

## 4. 原始数据、脚本、操作步骤存档

必须持久保存：原始文件对象和hash（包括全部输入及其许可）、清洗机器数据、schema/字典/质量与血缘、每次方案revision、确认/freeze、split、实际执行代码模板及渲染配置、模型/预处理、指标/预测、环境锁/镜像digest、操作事件、失败/取消与预算结算。首次资产进入即指定保留期限和删除策略；不可悄悄只存清洗后的CSV。

实际代码存档分两个层次：`execution/src/`存本job执行的冻结源码，`replay/src/`存可读的等价重跑入口。两者关联code_digest与验证结果；不把LLM事后生成的脚本当实际运行代码。脚本需覆盖原件解析/结构清洗/划分/预处理/训练/评估/预测，某阶段无法导出时说明缺口，不能宣称全流程复现。

操作事件记录event_id/sequence、actor、role、action、input/output_refs与hash、plan_revision、时间/耗时、status、request_id、approval_ref、预算变化、错误码。人工修改和自动工具调用都记录；脱敏提示摘要/版本可留，模型私有思维链不收集。回放事件用于检查过程，默认不重新执行外部动作。

新增存档目录在旧实验包基础上扩展：

```text
raw/manifest.json                 # 原件ID、字节hash、大小、许可与保留期
raw/files/*                       # 仅有原件导出权限时包含
cleaned/{dataset,schema,quality,lineage}.json
governance/{dictionary,rules,decisions}.json
execution/{manifest.json,src/*}    # 实际执行代码和配置
replay/{src/*,README.zh-CN.md}      # 固定入口、复现命令与验证范围
steps/events.redacted.jsonl        # 完整有序操作，不含密钥/私有推理
agents/{roles,messages.redacted,prompt-versions}.json
plans/*  data/split-manifest.json  environment/*
results/*  figures/*  models/*  checkpoints/*
```

存档级别：完整内部存档（按租户权限/留存）→完整授权导出（含原件/权重，允许离线复跑）→引用导出（需授权输入）→脱敏教学包（仅合成样本）。界面显示级别和不能复现原因。所有文件manifest校验；暂存→hash→原子提交。存档任务独立archive_status，不因导出失败丢掉已完成评估。数据删除对原件、派生数据、模型、预测、索引与缓存建立清理清单；备份和外部已下载副本不虚称瞬时彻底删除。

## 5. Agent能力与图片逐项映射

### 5.1 真实角色和编排

数据实验采用GoalPlanner（独立LLM目标/方案）→PlanReviewer（独立上下文检查时点/遗漏/指标合同）→用户确认→程序split/训练/评估→ReportWriter（独立LLM证据解释）。Reviewer最多一次返工，schema不合法最多一次修复；非法授权/数值错误由程序阻断，Agent投票不能放行。复杂报告可加DictionaryRetriever，只拿有ACL的口径资料。简单任务可只用Planner+程序报告；记录为何启用多角色及费用。候选job并行属于工具计算，不冒充多个Agent。

消息envelope：schema_version/message_id/run_id/experiment_id/step_id/sender_role/receiver_role/parent_message_id/plan_revision/input_refs/output_schema/status/request_id/sequence。服务端绑定org/actor授权，不信任模型传的tenant。私有上下文仅本角色必要资料；共享上下文为版本化schema/profile/批准计划/脱敏结果引用。缓存键含org、actor scope、resource hash、prompt/model/config版本与用途；禁跨组织缓存命中。消息写入前验证schema及父步骤；重复message_id/step dispatch幂等。

时间线显示角色、模型/配置版本、输入输出摘要、交接对象、耗时/费用、复核意见与人工动作；图节点与事件真实对应。恢复依赖PG状态/CAS/fencing与LangGraphcheckpoint，不能通过“重新放一遍聊天”恢复外部动作。

### 5.2 能力矩阵

K代表Kimi图，A代表多Agent图。每行说明可验收功能；均为增量目标，不继承旧文档的已实现声明。

| ID/图片能力 | 具体交付 | 阶段/验收 |
| --- | --- | --- |
| C01 K语言/异步/API、A工作流设计 | Python job/TS控制台、严格schema、请求外排队、依赖DAG与异常分支 | M1，AG-01 |
| C02 K流式/结构化输出 | JSON严格计划；先事件轮询，后SSE cursor重连且重新鉴权 | M1/M4C，AG-01/12 |
| C03 K Prompt/few-shot/上下文预算 | 角色提示版本、业务样例、资料与指令分层、摘要压缩及引用保留 | M1，AG-01/05 |
| C04 K Function Calling、A工具分配 | tool schema、读写类别、角色白名单、服务端资源校验 | M1，AG-04 |
| C05 A角色边界/协议/任务依赖 | 三独立角色、envelope、串并行、确定合并与完成标准 | M2，AG-02/03 |
| C06 A编排/冲突/反思 | 主管+流水线+复核；有限返工；规则冲突转用户 | M2，AG-03 |
| C07 K LangGraph、A状态/恢复/人机协作 | 持久节点、计划确认/冻结、崩溃恢复、接管、可见角色时间线 | M1/M2，AG-06 |
| C08 A容错/防循环 | 步数/轮数/总耗时/token预算、重复状态检测、错误分类/降级 | M1，AG-03/06 |
| C09 K RAG/混合检索/rerank/引用 | 组织字典与规则chunk；BM25+pgvector；固定reranker；来源版本/ACL | M4C，AG-07 |
| C10 A共享/私有/长期记忆、K记忆 | 确认的字段规则可存、可查看修订删除；任务摘要不自动变组织事实 | M2基础/M4C检索，AG-05/08 |
| C11 K MCP | 受限datasets.read/plans.create/experiments.get工具；scope校验，确认仍走业务审批 | M4C，AG-09 |
| C12 K组件/轨迹/端到端eval、A评估调优 | golden集与独立holdout、程序断言+辅助Judge、失败切片、CI门控 | 每阶段，AG-10 |
| C13 K tracing、A消息回放/追溯 | request→run→step→role→tool→artifact链路；OTel及一种授权trace后端 | M2基础/M4C后端，AG-11 |
| C14 K路由/缓存/灰度/成本、A成本控制 | 复用团队模型路由、预算与费用；授权缓存；降级显式、冻结版本灰度回退 | M1/M4C，AG-11/12 |
| C15 K注入/输出校验、A安全/合规 | 上传内容不提权、权限外置、恶意样本、脱敏审计、外部写绑定批准 | 每阶段，AG-04/07/09 |
| C16 K英文沟通/Git/CI/作品证据 | 中英架构说明、固定验收报告、合成演示；Git存在后保留实际提交/CI引用 | 每阶段，DOC-01 |
| C17 K私有化vLLM/Ollama | 兼容供应商adapter、模型许可/profile/出域策略与真实调用验收 | M4C可选，专项 |
| C18 K LoRA/QLoRA与RAG取舍 | 数据许可、同任务prompt/RAG/微调对照、独立评估、GPU预算 | M4C可选，专项；不由MLP验收代替 |
| C19 K多模态/语音/STT/TTS/A2A | 先M4B文本/图像数据模型；语音实时与跨平台Agent协议另立接口测试 | M4B及M4C可选，专项 |
| C20 K DPO/RL/CUDA优化 | T08受控RL模板；LLM偏好训练/自定义CUDA核另立训练与硬件验收 | M4B及研究专项 |

A图13项核心主题及其工作流落地要求映射C01/C03–C16；K图基础与中级工程主题映射C01–C16，高级/可选项C17–C20单独标记。覆盖按这些冻结主题逐行验收，不把可选待实现项计为已覆盖。自由去中心协商/纯辩论作为对照案例，不进入默认训练决策；AutoGen/CrewAI/Semantic Kernel只记录取舍，不为框架名字引入重复状态系统。

RAG文档只存业务字典/规则，默认不嵌入客户训练原始行；查询先确定ACL范围，检索/重排/引用/缓存再次检查版本与撤销。MCP身份与scope须映射业务用户和组织，不能使用共享管理员令牌。Trace默认只传脱敏ID/摘要/计量，原文内容单独受授权保留，不按图片建议无条件记录完整LLM输入输出。

## 6. 增量接口、数据与文件

沿用旧datasets/experiments/compute API。新增以下公开合同（拟实现）：

| API | 合同 |
| --- | --- |
| GET /api/v1/algorithms | 当前组织可用条目、能力/参数schema、版本/profile与不可用原因 |
| GET /api/v1/datasets/:id/lineage | 仅授权节点/边；隐去不可见祖先细节 |
| GET /api/v1/datasets/:id/quality | 固定规则版本、计数/脱敏样例 |
| POST /api/v1/datasets/:id/governance/revisions | expected_revision、字典/规则建议；409防覆盖 |
| POST /api/v1/datasets/:id/governance/revisions/:revision/publish | 发布权限、revision/hash、用途；审批策略服务端执行 |
| GET /api/v1/experiments/:id/steps | 游标、有序脱敏操作与Agent交接引用 |
| POST /api/v1/experiments/:id/reports | results_hash、报告格式/策略、幂等键；独立report_run_id |
| POST /api/v1/algorithm-versions | 管理员提交审核包，返回build/eval任务；不立即执行 |
| POST /api/v1/algorithm-versions/:id/publish 或 /revoke | 精确版本/hash、审核与能力授权；不能修改历史版本 |

ML schema v2新增domains/input_manifest/adapter_ref与新任务枚举；v1仍按原合同支持。扩展不增加任意kwargs。新增权限governance:read/manage/publish、algorithms:read/register/publish、reports:create，菜单/守卫/前端/权限注册同步；保留旧experiments/datasets权限。

在旧wb_dataset_schemas/wb_ml_*之外新增版本化治理记录、lineage edges、algorithm versions、agent messages/role executions、archive manifests；名称建议`wb_data_governance_revisions`、`wb_data_lineage_edges`、`wb_ml_algorithm_versions`、`wb_ml_agent_messages`。尽量复用events/artifacts存储步骤与脚本，避免第二套状态真相。租户表FORCE RLS；消息/血缘所有父对象同租户；平台算法全局字典与租户授权表分开。控制台Prisma仅身份/菜单，执行表Python迁移。

增量文件建议：`app/workbench/data/{governance,lineage,quality}.py`；`app/workbench/ml/adapters/`与`torch/templates/`；`ml/{catalog,provenance,report_bridge}.py`；`app/agents/{contracts,roles,context,review}.py`；`app/knowledge/{index,retrieval,acl}.py`；`app/mcp/`。Next新增数据详情治理/血缘与算法目录页；实验详情新增操作存档与角色交接；Nest新增对应controller/DTO/guard。以上均计划路径，开发时先检查实际同名模块和提取可复用代码。

## 7. 技术依据与未解决项

已核对官方入口：[scikit-learn学习与工具分类](https://scikit-learn.org/stable/)、[模型选择与评估](https://scikit-learn.org/stable/model_selection.html)、[PyTorch领域教程](https://docs.pytorch.org/tutorials/domains.html)、[MCP Python授权接口](https://py.sdk.modelcontextprotocol.io/run/authorization/)。这些支持库/接口选择，不证明本项目安装版本或已实现能力。正式SDK与协议版本须实施时锁定。

待实测：每adapter资源/样本上限、CPU/GPU池及目标并发、训练确定性容差、扩展库许可证和预训练数据许可、RAG holdout基准、私有模型资源。缺少环境不会删除需求，记录阶段blocked与缺口。旧交接中的2万行/2GB等是首版profile提案，不直接用于全部SVM/Spectral/Transformer。
