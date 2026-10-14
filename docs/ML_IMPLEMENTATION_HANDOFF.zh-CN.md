# 自然语言机器学习与PyTorch：实施设计和新对话交接

2026-10-14实际增量请先读[当前交接状态](ML_M0_HANDOFF_STATUS.zh-CN.md)、[实施记录](ML_IMPLEMENTATION_REPORT.zh-CN.md)与[测试记录](ML_TEST_REPORT.zh-CN.md)：持久治理与独立真实ML计算核心已有本地代码，但M0/M1/M2尚未完成或部署。以下设计中的拟新增文件必须以当前源码逐项核对，不能把历史“未实现”或本批单项测试当总体事实。

版本1.0；日期2026-10-13；项目 `D:\appspace\agent-workbench`。

2026-10-13增量范围：用户进一步要求常见ML/DL算法广覆盖、扩展算法库、原始数据/实际Python脚本/操作步骤存档、与数据分析治理联动，以及图片Agent能力落地。以[增量需求合同](DATA_AI_PLATFORM_REQUIREMENTS.zh-CN.md)、[详细设计](DATA_AI_PLATFORM_DESIGN.zh-CN.md)、[测试规格](DATA_AI_PLATFORM_TEST_PLAN.zh-CN.md)、[使用方法](DATA_AI_PLATFORM_USER_GUIDE.zh-CN.md)补充本文件。M0–M3安全与执行合同继续有效；旧“首版不做”的域扩展纳入总体M4A–M4C分期范围，不能再据此永久排除新增要求。此轮仍仅文档交付，未新增运行能力。

状态：待开发的实施合同，不是已实现/已部署声明。本次只编写文档，不安装ML依赖、不迁移业务库、不启动训练、不更改生产。与[R4受控ML设计](CONTROLLED_ML_DESIGN.zh-CN.md)、[R5 PyTorch设计](PYTORCH_EXECUTION_DESIGN.zh-CN.md)配套阅读。本文件将既有方案落到当前代码接口、增量文件、状态和开发顺序；有冲突时以本文件明确的实施收敛为准，保留原设计而不重写历史结果。

## 1. 产品目标、使用场景与非目标

用户拿到表格后，用自然语言提出预测或探索目标，检查并确认系统生成的实验方案，得到真实计算的指标、误差解释、预测文件及可复现实验包。系统必须允许结论“样本不足”“没有优于简单基线”“本任务不值得用深度学习”，不能只为展示模型而承诺高准确率。

| 场景 | 用户表述 | 必须追问/明确 | 工作成果 |
| --- | --- | --- | --- |
| 客户流失二分类 | 用这些客户行为预测下月是否流失 | 标签来源、客户ID、预测时点、行为可用时间、漏判/误判代价 | 基线/候选对比、阈值、PR指标、批量风险分数、误差和实验包 |
| 业务金额回归 | 用现有订单字段估计订单金额 | 目标字段、估计发生时点、结果之后才出现的字段、金额单位 | MAE/RMSE、基线、残差、预测/真实值、可重跑脚本 |
| 客户分群 | 帮我归纳几类客户特征 | 客户样本单位、用于分群字段、敏感信息、希望解释的维度 | 聚类标签、群体统计、稳定性/轮廓值、明确无真实分类准确率 |
| 异常筛查 | 找出可能异常的交易 | 异常业务定义、误报代价、允许的特征 | 异常分数/候选清单，不自动删单/处罚 |
| PyTorch学习和实验 | 把清洗数据交给PyTorch训练一个分类模型并保存过程 | 同样的目标/划分/标签、模板与预算 | Dataset/DataLoader、学习曲线、best checkpoint、脚本/说明、基线对照 |

首版不做任意Notebook/脚本执行、在线预测服务自动发布、任意模型上传、LLM微调、推荐、多标签/多目标、图像/文本/音频、专用时序预测、分布式训练。选择时间划分不等于支持完整预测框架。上述扩展必须另立数据/资源/验收合同。

## 2. 当前代码事实与必须补齐的前置条件

### 2.1 可复用部分

| 现有路径/对象 | 实际能力 | ML如何使用 |
| --- | --- | --- |
| `app/workbench/data/contracts.py` | 严格DataPlan，白名单操作、精度和问题字段 | 沿用合同思想，ML另设ExperimentPlan，禁止透传自由kwargs |
| `data/readers.py`、`engine.py`、`workbook.py` | 有界读取/清洗、稳定来源行、十进制处理、数据包和快照报表 | ML读取清洗机器产物，不从带转义CSV/格式化Excel反推原值 |
| `data/schema.py` 的wb_dataset_versions | id/run_id/tenant/owner/content_hash/manifest；版本元数据与RLS设计已在本地代码 | 补数据版本读取/API/schema/产物引用合同，不另建一套重复的清洗版本表 |
| `data/workflow.py` | workflow_version=4，真实LangGraph节点，确认hash，输入hash核对，原子成果发布 | 实验独立状态机/Worker；保留确认与版本绑定原则 |
| `app/store.py`、`db.py`、`migrate.py`、`security.py` | PG/SQLite、租户上下文、签名、短事务 | 新表继承租户/父资源RLS；生产PG，不用SQLite证明隔离 |
| `app/worker.py` | 既有Run队列/租约/恢复，版本分发 | 不向办公Worker塞ML训练；增加独立ML控制入口 |
| `app/providers.py`、`usage.py` | 团队模型路由和调用账本 | 仅计划/解释LLM调用复用，训练时间另记账 |
| `app/workbench/storage.py`、`api.py`、wb_outputs | 路径范围、任务/产物和下载控制 | 用受限文件服务，ML不能暴露宿主绝对路径 |
| Nest `modules/agents` 与Next `components/workbench` | 组织/RBAC、签名代理、计划确认UI | 新实验模块复用守卫/租户，不绕过Console直接公开执行服务 |

当前Excel R2仍在本地验收，未确认生产发布；现有manifest仅有输入asset引用、plan_hash、row_count、artifact名及content_hash。它没有完整ML特征schema、学习适用结论、split、预处理拟合记录、训练环境锁或模型。没有现成用户数据版本API，也没有合格ML资源池。当前依赖清单未纳入scikit-learn/PyTorch。不得把以上前置项写成已经存在。

### 2.2 实施前检查清单

1. 阅读根README、`console/AGENTS.md`、本文件、R4/R5；检查工作区已有改动，保留Office开发结果。此目录当前没有可依赖的Git提交状态，实际开发时重新检查，不假定干净或自动git init。
2. 核对R2源码/数据库/前端部署是否一致。若未部署，可在隔离环境接清洗数据；不得为了测试ML覆盖正式Office服务。
3. 新增用户数据版本列表/详情/适用检查，以及可按id定位的机器数据产物；必须经过来源任务权限与hash验证。
4. 训练依赖使用独立锁文件和镜像。当前主项目依赖范围不是可复现训练环境锁，实施时生成精确版本/镜像digest并保存到实验。
5. 提供独立开发训练池先做小数据；生产训练池没有准备好时UI显示不可用且启动接口拒绝，其他页面继续可用。已有服务器资源有限，不默认同机放行训练。

## 3. 分期实施范围与交付门槛

| 阶段 | 范围 | 结束条件 |
| --- | --- | --- |
| M0 数据接口 | 数据版本、schema、profile、用途/保留/权限、golden ML样本 | UI可选授权版本，机器值/row_id/hash正确，RLS通过 |
| M1 监督学习 | 回归、二/多分类，Dummy＋最多3个候选，随机/实体/时间划分，确认、训练、最终评估 | 基线/防泄漏/预算/取消/故障恢复/批量预测通过 |
| M2 探索与交付 | KMeans/PCA/IsolationForest，实验包、独立重跑、误差解释、删留策略 | 没标签不造准确率，干净锁定环境重跑，导出及权限通过 |
| M3 PyTorch | 小表格MLP分类/回归，传统基线、Dataset/DataLoader、epoch恢复 | tensor/标签/最佳模型/独立测试/恢复/复跑通过 |
| M4 扩展 | GPU、图片/文本、更多算法和模型服务 | 单独资源和产品验收，未满足不自动启用 |

建议新对话先完成M0→M1→M2，再M3；每阶段有可运行纵向闭环，不能先搭空菜单然后宣称完成全部ML。M1–M3必须共享数据和实验合同，避免日后重写。

## 4. 用户流程、页面与交互状态

1. /analytics的已完成清洗任务显示“用于机器学习”，携带dataset_version_id；Office兼容状态与数据学习适用状态分别显示。文档尚待Office兼容不必阻断数值已核验的机器数据，若用户导出办公报告则仍做双Office。
2. /datasets：授权版本、来源任务、行列、schema、hash、留存、eligibility。原始CSV可以先走清洗路线，不能把未核验上传直接当已清洗版本。
3. /experiments/new：选择版本→目标/标签/样本单位→业务时点与排除字段→划分→预处理→候选/指标→预算/隐私→审阅确认。带questions时不能训练；计划修改使旧确认失效。
4. /experiments：列表、任务类型、状态、创建者、预算/已用、输入版本、开始时间；组织切换清空旧请求和缓存。
5. /experiments/[id]：计划/来源、阶段和事件、基线/验证对比、误差、资源/费用、checkpoint、导出和预测。训练期间只显示train/validation指标；finalize前没有test分数面板。
6. 训练结束进入awaiting_finalize；用户确认候选/阈值/预处理hash后独立测试。若候选均无效，failed并保留原因；有效模型未优于基线仍可completed但结论显著标记。
7. /experiments/[id]/predict：选新数据版本并检查schema，确认批量预测。输出独立文件，不覆盖输入、不自动触发客户通知或业务决策。

UI覆盖首次空态、加载、无权限、已删除版本、资源不可用、方案生成失败/需补充/过期/冲突、排队、各阶段、取消处理中/已取消、OOM/超时、已完成但未优于基线、不可完整复现。每个按钮由后端权限/状态判定，前端隐藏不是权限防线。

## 5. 服务边界与执行架构

采用现有Next＋Nest业务控制、FastAPI实验控制、LangGraph规划状态、专用训练任务的分层。

| 组件 | 持有权限 | 责任 |
| --- | --- | --- |
| Next页面 | 用户登录会话 | 展示、编辑、确认，不持供应商/DB密钥 |
| Nest ExperimentsService | 用户组织权限、短期内部签名能力 | DTO、RBAC、审计、签名代理；LLM统一已有原生fetch/路由策略 |
| FastAPI实验控制 | 有限实验API数据库角色 | 校验版本/冻结计划、短事务、预算预占、事件和读取 |
| ML supervisor | 专用队列/状态存储，有限资源管理权限 | 领取job、启动受控容器、续租、取消/回收、核验成果并原子提交 |
| ML job容器 | 本次只读输入、本次输出目录，无平台密钥 | 固定白名单训练/预测/eval代码，资源限制，默认无网络 |
| 解释节点 | 脱敏汇总指标与指定样本 | 生成有证据的文字报告，不能编造数值或重新选择test模型 |

LangGraph拟定节点：GoalPlanner → EligibilityGate → PlanReview（等待用户）→ SplitBuilder → BaselineJob → CandidateJobs → SelectionReview（等待finalize）→ FinalEvaluationJob → ReportWriter → ArchivePublisher。固定工具节点不是LLM Agent；不把一个planner换角色名就称并行多Agent。planner可用团队LLM，报告解释可用同路由独立上下文；使用配置快照/Token账本。LangGraphcheckpoint用于恢复控制过程；训练文件、外部作业和预算仍需各自幂等与提交合同。

训练绝不在HTTP请求或数据库事务内fit。不开放Docker socket给Web/API/job。单机试点的supervisor有受限运行器权限和明确镜像/挂载白名单；不能说拥有宿主Docker管理权限等于强沙箱。容器安全与主机权限另做攻击面验收。以后可替换任务后端，但不必首版上Kubernetes。

## 6. 数据版本和机器数据合同

新增`GET /datasets`及`GET /datasets/:id`，以授权DatasetVersion为唯一入口。当前manifest中的artifact名必须先通过run_id查wb_outputs并验证其sha256，再读safe_path范围内文件；禁止客户端提交本地path、URL、tenant、owner。新增machine_artifact_id、file_sha256、logical_hash、schema_ref/hash、cleaning_plan_hash、lineage、retention_policy，先兼容旧manifest，无法可靠定位旧数据时显式requires_migration而不是猜路径。

机器格式v1沿用dataset.json的columns/numeric_columns/date_columns/rows/content_hash，并扩充独立schema：字段名、logical_dtype、nullability、role、unit、精度、是否隐私、available_at说明。JSON数值字符串须依logical_dtype解析；ID必须保持文本。行中的__wb_row_id是机器来源标识，不能训练作特征；关联时额外来源链放lineage，避免重名列或多源样本无法追踪。

分别核验文件sha256与logical_hash：前者对实际字节；当前engine的content_hash精确为`sha256(json.dumps(serialized_rows, ensure_ascii=False, sort_keys=True).encode())`，包含行顺序与机器来源标识，不包含columns列表，使用Python JSON默认分隔符。M0必须按此v1算法重算并用golden样本验证，不能擅自改为紧凑JSON或columns＋rows后仍称同一hash。schema/列顺序独立绑定schema_hash；修改schema生成新schema版本/数据版本关联，不能沿用旧计划确认。未来统一canonical JSON或Parquet要显式升hash版本并兼容旧记录，不静默取代。

数据预检：行列与细胞总量、空集/全空/inf、数值范围、标签类型、样本/标签数量、重复row_id/实体、未知类别、长文本、高基数、时点可用性、敏感字段。文本自由语料首版不编码，类别列可用受控编码。保留少量脱敏profile给模型，不默认发送整张训练数据；用户发送许可与来源scope在审计记录。

结构清洗与统计学习预处理分开：trim/明确格式转换/业务规则过滤可在清洗版本发生；全数据均值填补、缩放、PCA、特征选择、目标编码等如果已提前fit，会导致验证泄漏。来源没有可核实处理历史，标preprocessing_provenance_unknown，用户不能靠点击确认把风险消除；严谨评估需回到适当原始版本重建。

## 7. ExperimentPlan v1（严格合同）

Pydantic extra=forbid，有限数值，枚举/范围/长度受控。Nest对应DTO校验公开字段，后端做跨字段/业务校验。客户端不能传构造器名、Python表达式、任意import、路径或自由callback。

| 字段 | 设计合同 |
| --- | --- |
| schema_version | 固定1；不认识版本422 |
| dataset_ref | version_id、logical_hash、file_sha256、schema_hash；服务器重核 |
| task_type | regression/binary_classification/multiclass/clustering/anomaly/pca |
| goal、label_definition | 业务问题、标签如何得到；监督学习必须target |
| sample_unit、entity_keys | 一行代表什么/同实体如何隔离；ID不自动当特征 |
| prediction_time、feature_availability | 预测发生时点、每字段可用时点声明；无法确认则questions |
| target/positive_label | 精确字段、合法标签映射，二分类正类需明确 |
| feature_refs/excluded_columns | 选字段及排除原因，不含target/row_id/未来字段 |
| split_spec | strategy、ratios或边界、group_keys、time_key、label_horizon/gap、seed |
| preprocessing_spec | 各列规则、缺失/未知类别/编码/缩放；仅registry键 |
| candidate_specs | algorithm_key/version及受限参数；最多3候选＋Dummy |
| metric_spec/selection_rule | 主指标方向、辅助指标、阈值策略、平局规则 |
| budget | fit次数、候选数、CPU/wall/RAM/磁盘/产物及LLM上限 |
| resource_profile | 服务器白名单profile ID与digest，不能任意device路径 |
| seed | 0..2^32-1，固定默认并记录；不是复现全部条件 |
| privacy/export_policy | 列/数据/权重/预测的脱敏与可导出范围 |
| questions/assumptions | 必需问题最多10；未解决不允许confirm |

实施样例（字段结构示意，最终以contracts生成schema为准）：

```json
{
  "schema_version": 1,
  "dataset_ref": {"version_id": "UUID", "logical_hash": "sha256", "file_sha256": "sha256", "schema_hash": "sha256"},
  "task_type": "binary_classification",
  "target": "churn_next_month",
  "positive_label": "yes",
  "sample_unit": "一位客户在一个预测时点的记录",
  "entity_keys": ["customer_id"],
  "prediction_time": "snapshot_date",
  "feature_refs": ["visits_30d", "orders_30d", "tenure_days"],
  "excluded_columns": ["customer_id", "snapshot_date", "closed_at"],
  "split_spec": {"strategy": "temporal", "time_key": "snapshot_date", "label_horizon_days": 30, "gap_days": 30, "seed": 42},
  "metric_spec": {"primary": "average_precision", "direction": "maximize"},
  "selection_rule": {"tie_break": ["lower_resource_usage", "registry_order"]},
  "candidate_specs": [{"algorithm_key": "logistic_regression", "params": {"C": 1.0}}],
  "questions": [],
  "assumptions": ["特征仅由预测时点之前30天数据计算；待来源证据核验"]
}
```

样例不是可直接请求的完整payload：实施时必须补完整截止时间/预算/权限等必需字段，且用生成schema输出可执行golden请求。防泄漏校验发现客户跨时间区间冲突时选择temporal_group或阻断，不能只因为示例有temporal就忽略实体隔离。

计划生成先拿有限schema/profile，LLM输出JSON后严格校验；最多一次有界修复，仍不合法则明确失败/提供表单。未知算法不能“最相近替换”。保存revision＋规范化plan_hash，有效期初始24h；每次修改或数据/schema变化使旧确认失效。hash不包含密钥。

## 8. 算法registry、适用性和预处理

| 任务 | 必跑基线 | 首批白名单候选 | 约束 |
| --- | --- | --- | --- |
| 回归 | DummyRegressor(mean/median按确认指标) | Ridge、DecisionTreeRegressor、RandomForestRegressor；HistGradientBoosting为验收后扩展 | y有限，单位明确；树深/叶节点/数量受限 |
| 二/多分类 | DummyClassifier(prior或most_frequent) | LogisticRegression、DecisionTreeClassifier、RandomForestClassifier | 正类/类映射固定；每区类别支持不足阻断 |
| 聚类 | 无监督参考统计/稳定性 | KMeans | k>=2且小于样本数，多个初始化受预算控制 |
| 降维 | 未降维参考统计 | PCA | n_components受min(n_samples,n_features)约束，train-only fit |
| 异常 | 确认的规则/分布参考 | IsolationForest | 分数仅筛查；contamination不等于真实异常比例 |
| PyTorch表格 | 同划分传统基线 | mlp_classifier/mlp_regressor | 模板固定，拒绝上传模型类 |

Registry返回支持任务、参数schema、默认值、约束、输入稀疏/dense要求、预算估算、环境版本和代码digest。初始参数上限提案：RF树≤100、树深≤12、最小叶≥2，Logistic max_iter≤500；k≤20，PCA维数≤50。最终值压测后固化profile，不直接称生产容量保证。

数值特征：有限值检查→训练集SimpleImputer（median）→需要时StandardScaler。类别：训练集缺失桶→OneHotEncoder(handle_unknown=ignore或确认策略)；未知计数出报告，不暗中fit新类别。数值ID不自动连续化；日期不能直接混入矩阵，必须确认受控日期派生规则及可用时点。全空/常量列先标识，按确认排除；相关/选择/降维仅训练拟合。

编码后特征≤1000作为初始上限，dense矩阵估算含副本和pipeline峰值；超过预算提前拒绝。为可审计首版M1不开放复杂目标编码、自由PolynomialFeatures、SMOTE、自动深度搜索；以后需fold内防泄漏验收。

## 9. 划分、防泄漏与最终测试

默认比例60/20/20，仅当适用性成立；不是任何数据都适合随机切分。初始监督样本至少100，任一评估区少于20提醒/阻断；分类每区每类最少5作为产品启发门槛，不能宣称统计充分。少数类不够、单类、主体太少、时间跨度不足分别报原因，允许改成描述统计而非硬训。

支持random_stratified、group、temporal、temporal_group；实现按seed/row_id稳定。随机分类分层，回归随机但不能忽略实体重复；group任一实体不跨区，比例可能偏离目标并显示实际比例；temporal按已确认时间边界，不随机打散，label窗口与gap/purge记录被排除行。temporal_group若无法兼顾样本量和实体隔离，needs_input，不自动退回random。

split_manifest含split_id、dataset/schema_hash、policy/seed、train/validation/test/excluded/unlabeled的row_id及理由、边界、计数、manifest_hash。标签缺失行进入unlabeled，不填补标签；近重复检测只能提示/按确认规则group，不能保证自动识别所有泄漏。

先划分，再训练集fit Pipeline/ColumnTransformer；CV仅发生在训练区，每fold重新fit；独立validation用于模型/阈值选择，test不参与候选/特征/阈值/早停选择。首版不默认CV，用户选时最多5fold且消耗fit预算；时间/实体CV策略必须相匹配。

finalize前冻结selected_candidate_id、params_hash、fitted_preprocessor/model_sha、feature/schema/split_hash、threshold、metric_spec与freeze_hash。final_evaluation只允许独立评估job读test标签；训练job挂载的授权bundle不含test分片。测试指标不能只在前端隐藏，候选事件/API/LLM上下文也不能返回。

评估失败可用同freeze_hash在新attempt中幂等重跑，不重新选择；已成功finalize重复请求返回原结果。依据test结果再改方案应新实验并标holdout_contaminated，不能把同测试集继续称独立验收。用户本来持有源数据，平台隔离不能保证人不会外部窥看；报告写清系统控制范围。

指标由程序计算：回归MAE/RMSE/R²（常量标签时R²按合同不可用），0目标不报告误导MAPE；分类precision/recall/F1、混淆矩阵、ROC-AUC在类别足够时、average_precision与PR曲线。二者AP与梯形PR-AUC不混名。阈值只从validation确认；多分类平均方式与类映射明确。探索只报内部指标/稳定性，不造“准确率”。

选择主指标比较，明确方向、有效性和声明容差；平局先较低资源再registry顺序，选择规则提前冻结。不得只输出获胜候选；失败及未改善候选也记录。误差图/切片记录样本量和隐私，少样本分组不做过度判断，特征重要性不能证明因果。报告解释节点出错不删除已计算指标，可交付程序报告并标解释未完成。

## 10. 数据模型、迁移、RLS及审计

执行元数据新增`wb_ml_*`表，避免与Console/既有通用对象重名。数据库migration采用版本化增量；不运行演示seed、不更改用户密码。

| 表 | 关键字段/约束 |
| --- | --- |
| wb_dataset_schemas | id/version_id/tenant/owner/schema_version/payload/schema_hash/created；parent版本同tenant |
| wb_ml_plans | id/tenant/owner/dataset_version_id/revision/payload/plan_hash/status/confirmed_hash/expires；不可修改已冻结版本 |
| wb_ml_experiments | id/tenant/owner/plan_id/parent_id/request_key/request_hash/status/freeze_hash/seed/environment_digest/created/finished；unique(tenant,request_key) |
| wb_ml_splits | id/experiment_id/tenant/owner/dataset_version_id/policy/manifest_ref/hash/heldout_status；一个冻结实验对应固定split |
| wb_ml_candidates | id/experiment_id/tenant/algorithm/version/params_hash/stage/status/metrics_ref/model_ref/attempt；unique(experiment_id,algorithm,params_hash) |
| wb_ml_jobs | id/experiment_id/candidate_id/kind/queue/status/attempt/lease_owner/lease_until/fencing_token/resource_profile/input_manifest/output_manifest/error_code；每次尝试独立 |
| wb_ml_events | id/experiment_id/tenant/sequence/type/actor/time/redacted_payload；unique(experiment_id,sequence) |
| wb_ml_artifacts | id/experiment_id/tenant/owner/name/kind/storage_ref/sha256/size/privacy/status；不把路径直接返回用户 |
| wb_ml_budget_reservations | id/experiment_id/tenant/reservation_key/profile/reserved/consumed/status/settlement_hash；unique(tenant,reservation_key) |
| wb_ml_checkpoints | id/experiment_id/candidate_id/job_id/attempt/epoch/kind/hash/manifest_ref/environment_digest/status；只提交完整文件 |

所有有租户表ENABLE/FORCE RLS；API显式tenant过滤，DB事务设置租户/actor/visibility，子表通过experiment/dataset父表同租户授权。读别人实验与用别人模型不能仅验证实验ID格式。训练容器无DB角色；supervisor角色有队列范围权限，不能沿用无限worker权限却宣称least privilege。下载/导出再核对父资源与删除/留存策略。

短事务把计划确认/状态CAS/事件/预算变更同提交，外部训练或LLM在事务之外。中间文件先写临时、fsync/rename、核hash后提交metadata；状态CAS失败不发布，孤儿文件由保留策略回收。实验状态是业务真相，LangGraphcheckpoint不替代数据库出版记录。

M0必须补旧版本兼容迁移和schema回填：可核验版本回填，不可核验标requires_migration；样本测试新建隔离库，app角色验证真正RLS、并发、备份恢复。SQLite只用于开发单进程合同。

## 11. API与错误合同

浏览器公开`/api/v1`经Next同源代理至Nest；Nest内部签名访问FastAPI`/api/workbench/ml`。不直接暴露训练任务端口。以下方法/路径均为拟新增，不是当前可调用接口。

| 方法/公开路径 | 输入和行为 |
| --- | --- |
| GET /api/v1/datasets | cursor/limit≤50；只返回当前用户可见版本 |
| GET /api/v1/datasets/:id | schema/profile/来源/有效状态，不泄漏绝对path |
| POST /api/v1/experiments/plans | dataset_ref＋goal＋隐私许可，Idempotency-Key；202返回plan_id/planning状态 |
| GET /api/v1/experiments/plans/:id | revision/hash/questions/status/expiry |
| POST /api/v1/experiments/plans/:id/revise | expected_revision＋strict plan；冲突409 |
| POST /api/v1/experiments/plans/:id/confirm | revision＋plan_hash；仅创建人，过期/未解决问题拒绝 |
| POST /api/v1/experiments | confirmed_plan_id/hash＋Idempotency-Key；重核数据/资源/预算，202 |
| GET /api/v1/experiments | 授权列表/分页/有限筛选 |
| GET /api/v1/experiments/:id | 状态、公开阶段、验证指标、权限能力、已用预算 |
| GET /api/v1/experiments/:id/events | after_sequence/limit≤100；轮询首版，不要求先实现SSE |
| POST /api/v1/experiments/:id/cancel | expected_state_version；幂等停止请求，未实际释放不叫cancelled |
| POST /api/v1/experiments/:id/finalize | candidate_id＋freeze_hash/验证配置；仅一次冻结，202评估 |
| POST /api/v1/experiments/:id/predict | 新dataset_ref/hash，Idempotency-Key；独立prediction_job |
| POST /api/v1/experiments/:id/export | export_policy/version；202，生成受控实验包 |
| GET /api/v1/experiments/:id/artifacts | 元数据及权限，不直接暴露存储路径 |
| POST /api/v1/experiments/:id/artifacts/:artifactId/download-ticket | 短期用户/文件/用途绑定ticket；传输逻辑复用现有机制而非新开匿名目录 |
| GET /api/v1/compute/profiles | 可授权profile和available状态，不暴露宿主详情 |
| POST /api/v1/experiments/plans/torch | TorchPlan扩展同一确认流程 |
| GET /api/v1/experiments/:id/checkpoints | 授权完整checkpoint，不返回半截/外来路径 |
| POST /api/v1/experiments/:id/resume | checkpoint_id/hash＋幂等键，兼容及预算核对 |

示例成功响应：`{id,status,state_version,request_id}`；错误`{code,message,request_id,retryable,details_redacted}`。401无登录；403操作权限不足；404不可见资源；409revision/hash/state/幂等冲突；422输入/方案不适用；429配额；503资源池未配置/不可用。已有网关HTTP映射若不同先统一公开合同，不让UI猜错误字符串。

新增权限datasets:read、experiments:create/read/manage/export、compute:use、experiments:finalize，同步菜单/前端/控制器/种子注册清单；生产只增量登记，不运行全库seed。仅创建者可修改/确认；管理员中止能力与读取源数据能力分开授权。服务签名绑定org/actor/method/path/请求摘要/用途/过期/nonce，不能重放为另一个实验动作。

## 12. 状态、幂等、恢复与并发

计划：planning→draft/needs_input→confirmed→consumed；revise生成新revision并清掉confirmed_hash；expired/cancelled不直接恢复旧确认。

实验：queued→preparing→training→selecting→awaiting_finalize→evaluating→completed。任一执行态可进入failed或cancel_requested，只有容器终止/回收确认后cancelled。产物导出失败不把有效评估改成不存在；分别记录archive_status=failed并可重试。预测也有独立status，不能把母实验改回training。

job唯一dispatch_key绑定实验/阶段/候选/配置hash，事务outbox或等价持久dispatch记录避免“DB排队但没有派发”。supervisor CAS领取＋递增fencing_token；所有状态/文件提交带token/attempt核验，旧Worker续租失败即停止提交。未知是否启动先按job_id查运行器，不直接重复启动。

首版sklearn不承诺中途fit恢复：中断重跑整个该候选attempt，已完成且hash核验候选可复用；重试重新预占并记录实际消耗。PyTorch只epoch边界恢复。checkpoint存在不代表外部作业自动只执行一次。

取消处理：CAS设cancel_requested→运行器终止专属容器/进程组→宽限期后强制→确认CPU/文件句柄资源释放→结算→cancelled。发布与取消由状态version/fencing CAS竞争，同一短事务写artifacts＋final状态；发布先成功后取消409，取消先成功后不得发布，不能二者都返回成功且数据矛盾。

默认系统重试最多1次，只对明确瞬时基础设施故障；非法数据、参数不适用、NaN、预算不足不盲重试。job丢失且资源使用未知标reconciling/usage_uncertain，不能记0或立即声称已取消。

## 13. 资源池、预算、依赖和隔离

初始实验上限提案：2万行、100原始列、1000编码特征、3候选＋基线、总fit≤12、CV≤5fold。各candidate的CV fits/refit和最终评估计入fit预算；不能只计算法个数。只做8个黄金样本压测不能证明线上SLO，必须实际验证目标并发和余量。

建议开发CPU profile 1核/2GB/15分钟、并发1；临时空间1GB、单产物50MB、实验包200MB，均为待压测默认提案。生产现有办公服务同机不可直接启用；先提供独立池并设ML_ENABLED=false默认，未配置合格pool API返回503。关闭ML不影响Office任务。

容器nonroot、只读rootfs、cap_drop ALL、no-new-privileges、network none、pids/CPU/RAM/wall/临时磁盘/文件限额、只读本job输入和专属输出；不挂宿主根目录、.env、Docker socket或其他客户目录。OMP/MKL/OPENBLAS/NUMEXPR线程数固定1，sklearn n_jobs=1；禁止用户超参绕过。取消后实际进程退出验收。

预算单位显式：CPU seconds/wall seconds/RAM峰值/存储/LLM tokens及费用估计分开。预占扣可用预算，成功/失败/取消按记录结算，释放未用部分；价格快照和币种记录，估价不是发票。重放结算仅一次。超时/OOM容器退出/磁盘超限上报可区分；日志脱敏且有大小限额。

计划服务可拿团队密钥，训练进程不能拿。job输入由supervisor生成受限manifest及授权bundle；输出只允许固定名称/格式及大小、无路径穿越/symlink逃逸。不要因为用户不能任意代码，就省掉依赖反序列化和数据文件攻击测试。

独立`requirements-ml.lock`、`requirements-torch-cpu.lock`及环境镜像：实施时锁Python/NumPy/pandas/scikit-learn/PyTorch/BLAS版本；官网stable版本不代表项目安装版本。原办公镜像不安装torch/GPU驱动。训练报告包括OS/架构/库版本/容器digest和运行profile。

## 14. PyTorch M3细化

TorchPlan继承dataset/split/metric/budget，加template_key/version/code_digest、feature_schema、target_mapping、hidden_dims、dropout、optimizer、learning_rate、batch_size、epoch_limit、patience、loader、reproducibility_policy、checkpoint/export_policy。

初始MLP模板：隐藏层1–3层、每层≤256、epoch≤50、CPU batch 16–256、num_workers=0；具体上下限按profile锁定。input_dim从已拟合特征schema推导，不能用户任填；回归输出1，分类输出K。loss/标签shape映射严格，二分类首版可统一2类CrossEntropyLoss，避免同时支持多种标签shape而校验含混；回归MSELoss，评估另报MAE/RMSE，反变换记录。optimizer先Adam，scheduler首版固定；扩展后才开放更多组合。

Dataset读取固定split/featurebundle，返回features/target/row_id。训练shuffle且generator seed固定；validation/test/predict不shuffle且不drop_last。数据dtype float32、分类target int64及范围、回归shape严格核对；finite预检，金额原始Decimal/字符串不被覆盖。预测按row_id恢复输入顺序，不能按batch顺序误配客户。

trainer执行train/zero_grad/forward/loss/backward/step，validation eval/no_grad，loss按实际样本数加权；选择best仅看验证主指标。NaN/Inf/梯度异常立即记录失败，不能把NaN JSON写合法指标。早停/阈值不访问test。deep模型对照同split传统基线，最终可以“不值得采用”。

checkpoint于完整epoch结束提交：model/optimizer状态、epoch、best/early_stop、Python/NumPy/Torch RNG、DataLoader generator状态、preprocessor/split/schema/code/env hashes、profile、tensor形状及完整性manifest。写临时→hash→原子提交→事件。中途崩溃重跑未提交epoch；不同配置新实验，不能伪称resume。

仅加载服务自身生成、授权且校验hash的模型。`torch.load`明确weights_only/map_location及允许格式，checkpoint中的RNG元数据用受控JSON/可验证张量而不是任意对象；实施时验证weights_only兼容性。用户.pt/.pth/pickle不进加载器。weights_only不是完整防恶意/资源耗尽措施，大小、tensor数量和shape仍限额。GPU不在M3默认范围，缺GPU不能静默换CPU。

复现：同固定CPU镜像/profile/输入/split/seed的预测和指标在golden测试声明容差内一致；不承诺跨硬件按位相同。启用deterministic配置遇不支持算子明确失败，不静默关闭。epoch恢复与连续训练比较指标/预测/样本计数；声明目标容差建议1e-6（指标）、1e-5（float32预测）需golden数据确认，不为掩盖问题任意放宽。

## 15. 模型保存、预测、实验包与留存

首版禁止用户pickle/joblib模型上传；内部sklearn模型若采用joblib，仅同平台自己生成、hash/tenant/环境匹配并在无密钥容器加载，不能称文件格式安全。skops/ONNX作为后续注册导出，须支持类型/等价/资源验证。

批量预测核对模型授权、冻结schema、缺列/重复列、单位、类别、数值范围/inf；字段顺序通过schema映射重建，不猜位置；多余字段明确忽略记录或拒绝，缺必需字段拒绝。未知类别按原计划策略，漂移是提示，不自动重新fit。输出row_id/预测/概率/异常标记及schema/模型hash；不覆写源数据。

实验包目录合同：

```text
manifest.json                  # 每个文件sha、版本、权限、复现范围
README.zh-CN.md                 # 目标、限制、复跑命令、模型来源
plans/{cleaning,experiment,torch}.json
data/schema.json
data/lineage.json
data/split-manifest.json        # 受权限保护，或获准脱敏引用
environment/{requirements.lock,image.json}
src/{load_data,features,train,evaluate,predict}.py
results/{baseline,validation,test,resource-usage}.json
results/predictions.csv
figures/*.png
models/manifest.json           # 受控模型hash/类型/环境
checkpoints/*                  # 若获准导出；PyTorch才有epoch恢复
audit/events.redacted.jsonl
```

完整数据/权重仅在授权允许时打包。默认导出无客户原文的数据引用包，要明确“需要授权输入，不能离线完整重跑”；提供合成演示数据只证明工具流程，不冒充客户原数据复现。文件hash不匹配或权限不足阻断，不在README写服务器路径/账号/密钥。

导出代码由固定模板生成，代码是实际registry/pipeline配置的可读表达，不是LLM临时重新写一套算法。隔离干净锁定环境执行并比较schema/row_id/指标/预测/数据hash；这种复跑通过才叫已证明可复现。Notebook说明可以导出，但不提供生产自由执行入口。

数据到期/删除：阻断新训练/预测/下载，终止活动job，清理输入/模型/预测/缓存/备份按实际留存政策推进；保留脱敏审计并标data_unavailable，不能承诺仍能完整复现。模型权重也可能包含隐私，不能因为删除源CSV就声称已彻底消除隐私。

## 16. 逐文件实施清单

以下“新增”均为计划路径；“修改”已有文件应先检查，不覆盖他人修改。不要求一次创建空壳全部文件，应随M0–M3交付。

### 16.1 Python数据桥接与ML控制

| 路径 | 阶段/职责 |
| --- | --- |
| `app/workbench/data/datasets.py` 新增 | M0版本repository、旧manifest兼容、schema/hash/授权机器读取 |
| `app/workbench/data/dataset_api.py` 新增 | M0列表/详情/eligibility路由，禁止客户端路径 |
| `app/workbench/data/schema.py` 修改 | M0新增schema表/字段的版本化迁移入口与RLS |
| `app/workbench/data/workflow.py` 修改 | M0发布machine artifact ID、schema/ref/hash，保持原子提交 |
| `app/workbench/ml/__init__.py` 新增 | 包边界 |
| `ml/contracts.py` | ExperimentPlan/请求/公开结果/错误schema |
| `ml/registry.py` | 受控算法/参数/任务/资源适用规则 |
| `ml/eligibility.py` | 数据、标签、时点、隐私、资源前检 |
| `ml/planner.py` | 有限profile＋模型路由，JSON规划/补充问题，不fit |
| `ml/split.py` | row_id划分、实体/时间/purge、manifest与hash |
| `ml/features.py` | 受控ColumnTransformer/Pipeline，train-only fit |
| `ml/baseline.py` | Dummy/无监督参考，统一指标 |
| `ml/search.py` | 有限候选/CV任务计划，fit计数，不自由搜索 |
| `ml/train.py` | 固定候选训练；无HTTP/DB/平台密钥 |
| `ml/evaluate.py` | 统一验证/独立test评估，freeze核验 |
| `ml/predict.py` | 冻结模型批量预测、schema与row_id映射 |
| `ml/report.py` | 程序指标报告＋有限LLM解释；失败可降级 |
| `ml/archive.py` | 固定脚本/manifest/权限导出、复跑校验 |
| `ml/repository.py` | 计划/实验/事件/状态CAS/幂等的短事务 |
| `ml/schema.py` | ML表版本化迁移/RLS/索引 |
| `ml/api.py` | FastAPI内部合同，scope/actor/资源校验 |
| `ml/workflow.py` | LangGraph控制节点/等待确认/冻结，独立thread_id |
| `ml/job.py` | 受控离线JSON入口，输入/输出manifest校验 |
| `app/api.py`、`app/security.py` 修改 | 注册路由/签名scope/请求摘要，原Office不放宽 |
| `app/migrate.py` 修改 | 增量ML迁移，不运行演示初始化 |

### 16.2 独立任务执行

| 路径 | 职责 |
| --- | --- |
| `app/jobs/contracts.py` 新增 | JobSpec/资源profile/fencing/输出白名单 |
| `app/jobs/resources.py` | profile白名单、限额/资源估算 |
| `app/jobs/runner.py` | 固定镜像/挂载/取消/退出码；拒绝自由command |
| `app/jobs/supervisor.py` | 独立ML队列、租约、dispatch幂等、回收/提交 |
| `app/jobs/budget.py` | 预占/实际结算/冲突/不确定账单 |
| `deploy/Dockerfile.ml` 新增 | sklearn独立受控运行镜像 |
| `deploy/Dockerfile.torch-cpu` 新增 | PyTorch CPU独立镜像 |
| `requirements-ml.lock`、`requirements-torch-cpu.lock` 新增 | 精确依赖/生成依据及完整性 |
| `compose.ml.yaml` 新增 | supervisor/pool独立可选部署；默认禁用，禁止覆盖办公Worker |
| `.env.production.example` 修改 | 非秘密示例ML_ENABLED/ML_POOL/PROFILE/预算/留存项 |

`app/worker.py`只在需要时扩展控制节点分发，不能直接执行长fit；优先让ML supervisor消费自己的表/队列，避免旧办公Worker误领未知workflow。部署期间版本不一致的任务准入需关闭。

### 16.3 PyTorch

`app/workbench/torch/`新增：contracts.py（TorchPlan）、registry.py（模板/参数）、dataset.py（row_id Dataset）、preprocessing.py（冻结预处理adapter）、loader.py（种子/样本完整）、models.py（MLP架构）、losses.py（任务标签合同）、trainer.py（train/val/早停）、metrics.py（复用统一指标）、checkpoint.py（完整提交/RNG/恢复）、evaluate.py（冻结test）、predict.py（顺序/反变换）、export.py（固定教学脚本）、workflow.py（实验控制扩展）、torch_job.py（无密钥执行入口）。

### 16.4 Nest控制台

基路径`console/apps/api/src/modules/`：

| 路径 | 职责 |
| --- | --- |
| `datasets/datasets.module.ts`、`datasets/datasets.controller.ts`、`datasets/datasets.service.ts`、`datasets/datasets.dto.ts` 新增 | 数据版本代理、权限、分页/DTO |
| `experiments/experiments.module.ts`、`experiments/experiments.controller.ts`、`experiments/experiments.service.ts`、`experiments/experiments.dto.ts` 新增 | 所有公开实验动作，守卫/签名/审计/严格DTO |
| `experiments/compute.controller.ts` 新增 | 可用资源profile，只返回可授权字段 |
| 主AppModule 修改 | 注册两个新模块；实施前找到实际路径 |
| `modules/agents/agents.service.ts` 按需修改 | 提取复用签名代理而非复制secret处理；路由白名单 |
| `prisma/seed.ts`、相关权限登记脚本 修改 | 新权限点三处同步；生产增量登记，不执行破坏性seed |

执行表不迁进Prisma重复建模；Console只负责业务身份/菜单，wb_ml表迁移在Python执行服务。审计与执行状态跨服务要request_id关联，不能伪称不同库有同一原子事务。

### 16.5 Next页面与组件

基路径`console/apps/web/src/`：

| 路径 | 职责 |
| --- | --- |
| `app/(app)/datasets/page.tsx` | 版本列表/选择/有效性 |
| `app/(app)/experiments/page.tsx` | 实验列表和状态筛选 |
| `app/(app)/experiments/new/page.tsx` | 向导入口，dataset_ref预选 |
| `app/(app)/experiments/[id]/page.tsx` | 实验详情、验证对比、冻结/评估/下载 |
| `app/(app)/experiments/[id]/predict/page.tsx` | 批量预测独立任务 |
| `components/experiments/ExperimentWizard.tsx` | 步骤状态/保存/校验 |
| `DatasetPicker.tsx`、`EligibilityPanel.tsx` | 授权版本/样本/用途/风险 |
| `GoalReview.tsx`、`SplitReview.tsx`、`FeatureReview.tsx` | 标签/时点、区间/实体、字段/预处理审阅 |
| `AlgorithmCandidates.tsx`、`MetricPolicyReview.tsx`、`BudgetReview.tsx` | 候选/指标/阈值/资源与确认 |
| `ExperimentProgress.tsx`、`MetricComparison.tsx`、`ErrorAnalysis.tsx` | 阶段/事件/真实指标/误差 |
| `FinalizeReview.tsx`、`TestMetrics.tsx`、`ModelWarnings.tsx` | freeze确认；test未授权不可请求；基线未改善提示 |
| `ExperimentArchive.tsx`、`PredictionReview.tsx` | 权限导出/复现范围/预测schema |
| `TorchTemplatePicker.tsx`、`TensorSchemaReview.tsx`、`TrainingOptions.tsx` | M3模板/shape/有界参数 |
| `ComputeProfilePicker.tsx`、`LearningCurves.tsx`、`CheckpointTimeline.tsx`、`ResumeReview.tsx` | M3资源/验证曲线/恢复 |
| `types/experiment.ts`、`types/torch-experiment.ts` | 从公开schema生成/验证同步，不维护漂移的手写合同 |
| `lib/experiments-api.ts` | 封装认证API/错误/分页/请求失效 |
| `components/workbench/Workbench.tsx` 修改 | 完成清洗任务的建模入口，版本/权限核对 |

组件列出的短文件名均在`components/experiments/`。请求失效键至少org_id＋user_id＋resource_id＋revision；切换组织/任务、退出时失效旧响应，不复现已有A/B/A缓存问题。

## 17. 测试数据、用例与可验证成功标志

所有测试用合成固定样本，生成seed/算法版本写manifest，不引用客户数据。训练准确率不是唯一验收指标。

| ID | 样本/动作 | 成功标志 |
| --- | --- | --- |
| ML-01 | 稳定线性回归数据，固定train/val/test | 基线和Ridge真实指标；golden容差、row_id/预测对应；独立复跑一致 |
| ML-02 | 二分类不均衡样本，明确正类 | Dummy和候选、AP/PR/混淆矩阵正确，不只accuracy |
| ML-03 | 多分类/单类/稀有类/缺标签 | 类映射、每区支持校验；缺标签隔离，不补标签；不适用明确阻断 |
| ML-04 | 同一customer多行、future_outcome特征 | 实体不跨区、未来字段排除/阻断；不能只按列名防漏 |
| ML-05 | 时间边界＋30天标签窗口 | gap/purge/excluded清单、time/group隔离准确，不能退回随机 |
| ML-06 | 测试分布均值远不同、CV类别差异 | imputer/scaler/selector只训练/fold fit，test未参与 |
| ML-07 | 未知类/全空列/inf/高基数/dense超预算 | 策略透明；超限提前拒绝，不能稀疏无界转dense |
| ML-08 | 重复创建/确认/finalize/结算 | 一次实验/冻结/出版/费用，参数冲突409 |
| ML-09 | 训练阶段API/events/LLM上下文访问test | 无test标签/分数；独立评估权限和输入bundle隔离证明 |
| ML-10 | 同freeze评估失败重试、成功重复finalize | 重试同配置可恢复，成功幂等；修改模型新实验/污染标记 |
| ML-11 | OOM/超时/磁盘/Worker崩溃/过期租约 | 错误分类、有限重试、旧fencing不能出版、预算不丢 |
| ML-12 | 取消与出版并发 | 单一CAS赢家；取消释放资源后终态，不出现取消后新下载 |
| ML-13 | A/B租户、同组织self visibility、外来模型/路径 | API与实际PG RLS拒绝，容器无密钥/其他目录/网络 |
| ML-14 | 候选部分/全部失败、无基线改善 | 不造指标；部分失败透明，全失败终止；无改善可诚实completed |
| ML-15 | 导出带数据/不带数据、hash篡改、干净环境重跑 | 权限/复现范围正确，篡改拒绝，golden指标预测一致 |
| ML-16 | 新schema缺列/多列/单位变/类别漂移 | 明确核对，冻结pipeline不重新fit，预测按row_id |
| ML-17 | 数据删除/到期且有活动job/已导出模型 | 禁止新用途、停job、留存/删除记录明确，不伪称可重跑 |
| ML-18 | 聚类/PCA/异常，无真实标签 | 正确内部指标/分群统计，稳定性和适用边界，不造准确率 |
| TOR-01 | MLP分类/回归shape/dtype/非法标签 | 正确输入/loss合同，非法输入提前拒绝 |
| TOR-02 | 最后batch不足/打乱行序 | train/val/test样本数正确，评估不丢样本，预测顺序正确 |
| TOR-03 | 连续训练与epoch提交后崩溃恢复 | best/optimizer/RNG一致，声明容差内指标/预测；不承诺mid-batch |
| TOR-04 | checkpoint半截/外来/错误hash/不同参数 | 拒绝；未注册.pt不加载，改参数新实验 |
| TOR-05 | NaN/资源超限/不支持确定性/GPU缺失 | 真实错误，无静默关确定性/换设备/无限减batch |
| TOR-06 | 传统基线对照、导出脚本复跑 | 同划分/相同指标和资源账，脚本确实使用Dataset/DataLoader |

拟新增测试文件：`tests/test_dataset_versions.py`、`test_ml_contracts.py`、`test_ml_split.py`、`test_ml_leakage.py`、`test_ml_pipeline.py`、`test_ml_metrics.py`、`test_ml_api.py`、`test_ml_security.py`、`test_ml_recovery.py`、`test_ml_budget.py`、`test_ml_archive.py`、`test_experiment_rls.py`、`test_torch_dataset.py`、`test_torch_training.py`、`test_torch_checkpoint.py`。复杂集成可分子目录但需要稳定ID映射。

新增隔离脚本：`scripts/generate-ml-acceptance.py`、`verify-ml-runtime.py`、`verify-ml-archive.py`、`verify-ml-live.py`、`verify-torch-runtime.py`、`verify-postgres-ml.py`。新增Nest回归脚本`console/apps/api/scripts/test-experiments.ts`并在package登记；这些目前不存在，不能让测试人员直接执行。浏览器用例需验证完整创建/审阅/训练/冻结/下载/预测流程，而非只API返回200。

M1正式通过：真实模型规划、严格合同、真实baseline/训练/独立test、实际PG/RLS、取消并发、资源隔离/预算、批量预测及证据齐全。M2增加完整导出重跑；M3增加epoch恢复及传统基线。Excel/PPT报告另按WPS＋Microsoft＋双向往返；缺环境记blocked而非pass。

## 18. 发布、运维与交接文档

新增环境变量示例：ML_ENABLED、ML_POOL_ID、ML_RESOURCE_PROFILE、ML_MAX_CONCURRENT、ML_DEFAULT_BUDGET_CPU_SECONDS、ML_ARTIFACT_MAX_BYTES、ML_RETENTION_DAYS。具体值只在合格profile验证后填写；没有池配置时禁用入口，不能自动借办公Worker跑。

发布步骤：独立库迁移/RLS/恢复验收→独立镜像压测/安全验收→现有业务数据库和文件备份并恢复核对→增量迁移→部署supervisor/profile但暂不放行→部署Console/前端→合成完整链路→有限开放。保留DeepSeek/日历和其他同机服务配置；不改DNS/密码/运行演示seed。回退先停止新准入和回收job，保留新表/成果；旧Office版本不能消费ML队列，不能回滚数据库覆盖新记录。

监控至少：队列长度/最长等待、阶段耗时、fit次数、CPU/RAM峰值、OOM/超时、租约丢失/孤儿job、取消回收时间、预算/账单不确定、产物完整性、跨租户拒绝、模型错误率和供应商失败。SLO须结合实际负载协商，不虚填“99.9%”。

每阶段完成新增/更新：`docs/ML_IMPLEMENTATION_REPORT.zh-CN.md`（实际架构/版本与设计差异）、`ML_TEST_REPORT.zh-CN.md`（执行证据和未测项）、`ML_OPERATION_MANUAL.zh-CN.md`（用户训练/预测/复现）、`ML_RUNBOOK.zh-CN.md`（运维/取消/恢复/留存）。这些是后续交付物，当前只本设计与测试手册已写。

## 19. 复制到新对话的启动指令

```text
请在 D:\appspace\agent-workbench 开发受控机器学习功能。
先读 docs/ML_IMPLEMENTATION_HANDOFF.zh-CN.md、CONTROLLED_ML_DESIGN.zh-CN.md、
PYTORCH_EXECUTION_DESIGN.zh-CN.md、TESTER_MANUAL.zh-CN.md、README.md及console/AGENTS.md。
检查并保留当前Office/Excel R2改动；核对源码、迁移和线上发布状态，不假定R2已部署。
以交接设计为实施合同，先完成M0数据版本桥接和M1监督学习纵向闭环，再M2导出/探索，最后M3 PyTorch。
复用现有组织/RBAC/模型路由/签名和用量；训练使用独立无平台密钥、无网络、有限资源的任务池。
实现计划审阅确认、真实基线/候选、严格划分防泄漏、冻结后独立test、取消/预算/恢复、批量预测与可复现存档。
不要用任意LLM生成代码在生产执行，不接受外来pickle/pt，不默认在现有办公服务器放行训练。
开工前简述本批功能成功标志；边开发边补实际设计、测试报告、操作手册与运行手册。
对未实现、未测试、未部署明确标注，Office输出以WPS和Microsoft双环境通过为标准。
不要擅自改生产密码、清库、跑破坏性seed或覆盖当前文件；遇资源池缺失先完成隔离开发和测试并说明上线缺口。
```

本指令不包含账号/密钥。新对话仍需按当时授权和环境权限处理生产部署；此文件不会创建新对话或后台任务。

## 20. 技术依据和方案取舍

规划/解释使用LLM，数值/训练使用确定的程序，选择少量有意义算法而非堆框架。LangGraph用于控制流；RAG用于以后有权限的业务定义/数据字典检索，不是训练必需。MCP用于以后公开有限数据版本/实验工具，不能绕过确认/RBAC；OTel可接训练job与Console的request_id/span，评估必须先有golden用例。这些应按增量价值实施，不为了技术覆盖破坏首版可靠闭环。

预处理仅训练拟合、使用Pipeline减少泄漏风险的实现依据：[scikit-learn常见陷阱](https://scikit-learn.org/stable/common_pitfalls.html)。模型持久化与不可信反序列化边界依据：[scikit-learn模型持久化](https://scikit-learn.org/stable/model_persistence.html)。PyTorch数据管线依据：[Dataset与DataLoader](https://docs.pytorch.org/tutorials/beginner/basics/data_tutorial.html)。链接用于技术依据，实施仍须锁实际依赖和运行验证，不能用文档当前版本当本项目已安装版本。
