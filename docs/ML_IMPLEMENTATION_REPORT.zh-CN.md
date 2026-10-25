# ML实际实施记录

2026-10-26：新增有界回归/分类/聚类/降维内核、精确源码运行池校验和按任务算法选择器。实现、真实CI与未上线范围见[算法扩展记录](ML_ALGORITHM_EXTENSION_20261026.zh-CN.md)；[完整算法目录与DL路线](ML_DL_ALGORITHM_CATALOG.zh-CN.md)。不将旧状态或菜单作为生产可用证明。

2026-10-15后续已启动M3独立CPU MLP核心；当前实现、真实隔离训练CI及M0–M2仍待关闭事项见[M3首批实施状态](ML_M3_IMPLEMENTATION_STATUS.zh-CN.md)。本地Torch池、公开入口和生产部署未标通过。

## 2026-10-15 收尾更新

租约异常恢复、组织配额计数、HTTP 拒绝判定及报告完整入包已修复并回归；[最新结果与未完成门槛](ML_REMAINING_20261015.zh-CN.md)。本地实现及测试不代表生产部署或 M0–M2 全部验收。

## 2026-10-14 21:31续跑：调度公平性与真实周期验证

本次修复retention_supervisor冷却记录占满候选窗口、坏治理策略反复占用批次的问题；新增失败审计/冷却，CLI输出每轮扫描完成计数。10项Python通过/1项PG skip，独立进程后续定时tick另1项通过；Nest数据权限/签名4项、Console lint及隔离Nest build通过。真实PG批次4通过/1失败，失败是既有Office extract子进程50秒超时，不能称整批通过；独立集群已关闭。Next与失败清洗单项复测最终状态见[本次精确证据](ML_CONTINUATION_20261014_2131.zh-CN.md)。

启动核对发现18:24交接落后于18:30–19:31源码：独立调度、ML实验API/UI、proposal/agents、预算账本/租约和runtime/worker已存在，必须先验证现有实现，不能按旧记录重复开发；本次未验收其完整训练业务链。M0仍缺原始共享资产/备份策略与完整派生传播及剩余浏览器权限/团队切换；M1/M2仍未整体通过。没有安装常驻调度服务、生产部署或训练；Office共享实现未改。

## 2026-10-14治理浏览器缺陷与退役核心

真实浏览器发现首次治理保存422，GovernanceReview现用dataset-governance.ts显式投影允许字段，test:datasets覆盖结构字段不泄漏。新增data/retention.py事务退役、计划失效、登记成果hash核验清理和重试，datasets与旧任务详情/下载统一阻断。真实PG与浏览器结果见[当前交接](ML_M0_HANDOFF_STATUS.zh-CN.md)。M0/M1/M2均未标为完成，生产未部署。



## 2026-10-14续跑收齐

新增持久元数据与嵌套计划防篡改、真实计划历史PG RLS、离线镜像及本地硬限/无网络真实容器训练和进程取消验收、独立Nest构建/新库浏览器fixtures。Windows/Linux各15项真实ML测试通过；浏览器登录/分析页通过，上传工具挂起失败，完整链路仍未验收。其他同日到期读取/下载增量保留。完整命令、证据、失败与余项见[续跑交接](ML_CONTINUATION_EVIDENCE_20261014.zh-CN.md)。M0/M1/M2仍未完成，生产未部署。

## 2026-10-14增量：部分完成，未部署

M0/M1/M2整体尚未验收完成。保留以下10月13日历史报告；本批没有修改办公收尾的 Workbench.tsx、DataPlanReview.tsx、data/contracts.py、workbook.py、runner.py，没有 git init、seed、清库或生产部署。

实际新增：

- `data/governance.py`：严格字段字典/单位/定义/标签/敏感级/可用时点、用途和到期检查；核验后持久旧schema回填、治理修订CAS/hash。机器值解析为独立Decimal/ISO datetime副本，保留原ID/公式文本与v1行hash，不反推CSV。
- 执行schema v4：wb_dataset_schemas、wb_data_governance_revisions、wb_ml_plans、wb_ml_plan_revisions，增量父关系/FORCE RLS；历史schema/治理/revision无API UPDATE权；启动要求v4，迁移完成才记录版本。只迁移隔离测试库。
- GET/POST datasets/:id/governance：现有签名/组织/SELF，写需datasets:manage及来源创建者；字节核验在写事务外，事务内再核快照与revision。Nest守卫/scope、增量权限注册和Next `/datasets`治理面板接通。普通角色不自动授权，生产未注册。
- `ml/contracts.py`：严格ExperimentPlan、最多3候选、参数/任务/指标/单位/正类校验、questions阻断、hash。
- `ml/repository.py`：创建幂等、修订历史/清旧确认、有效期、确认重核治理/来源/清洗确认hash。尚未接公开实验API或真实团队LLM。
- `ml/split.py`：稳定row_id随机/实体/时间/时间实体划分，显式边界/gap/跨区实体排除/缺标签区/类别支持；不静默回退。
- `ml/train.py`：真实Dummy、Ridge/Logistic、DecisionTree、RandomForest，训练-only imputer/scaler/encoder；验证选择、模型/plan/split冻结、独立test调用、row_id预测与单位核对。计算函数不接候选test输入，但尚无服务端评估权限/独立test容器、持久finalize幂等或CV。
- `ml/explore.py`：真实KMeans/PCA/IsolationForest，内部结构/解释方差/筛查分数；无伪造准确率。仅计算核心，未接业务实验及探索预处理合同。
- 独立`.ml-venv`/`requirements-ml.lock`/`verify-ml-core.py`：固定版本、单线程、剔除平台密钥环境的合成子进程。未验收硬资源/网络隔离，不能充当生产池。

600行真实回归：Dummy+3候选共4 fits，验证选Ridge，独立test120行，MAE=0.023338045577329925、RMSE=0.026125890889015384。`.test-runs/ml-acceptance-verified-20261014/evidence/`保存plan/split/结果/预测/内部模型/实际执行源码/hash；这是合成计算证据，缺原件清洗复跑，不称完整授权包。

剩余：完整适用检查及其确认准入集成、到期删除/派生清理、浏览器清洗→治理→选择及A/B/A；真实Planner/Reviewer/ReportWriter；完整实验API/UI；独立合格CPU池、预算/租约fencing/取消/恢复、test独立权限和幂等；业务预测；原件授权/完整包干净复跑/分析和Excel/Word/PPT联动。当前持久confirmed核心不等于完整数据适用准入，更不能直接开放训练。M3/M4未开展。生产训练未开放。

日期：2026-10-13。当前批次：M0数据版本桥接第一批；本地代码交付，本ML对话未执行生产部署，M0整体尚未验收完成。需求与总体阶段保持[增量合同](DATA_AI_PLATFORM_REQUIREMENTS.zh-CN.md)。

协调更新：本ML对话未执行生产部署；办公对话通知其发布包可能包含部分M0 Python文件，但权限尚未登记，该消息未独立核验，不能据此认为M0生产可用。实际集成交接见[状态记录](ML_M0_HANDOFF_STATUS.zh-CN.md)。

## 已实现

- FastAPI `GET /api/workbench/datasets`：授权版本列表，limit 1–50，UUID cursor分页，按来源run_id筛选；仅列出已完成workflow v4的数据版本。
- `GET /api/workbench/datasets/{id}`：验证数据版本和来源任务同租户/SELF权限，解析登记的机器产物，校验实际字节sha、v1行数据hash、行标识、schema与列顺序、行列/细胞/文件限额、数值有限性。仅返回schema/profile及hash引用，不返回原始行或本地路径。
- 旧manifest兼容：只从同来源任务的`wb_outputs`定位`dataset.json`；可验证旧版本标`verified_legacy`，无法定位/结构未知标`requires_migration`。没有按名称猜宿主路径。
- 清洗工作流发布manifest增加machine_artifact_id、file_sha256、logical_hash/hash_version、schema/schema_hash和未配置的留存状态。未改已有四种产物及Office兼容门槛。
- Nest `datasets`模块：组织/权限守卫、query DTO、签名代理，新增`datasets:read`。数据版本查询参数也绑定内部签名；其他Office接口继续使用原签名合同。
- Next `/datasets`：版本选择、hash核对结果、字段类型/缺失统计、来源、适用性原因；加载/空态/无权限/错误/分页；组织、用户、筛选变更清理请求与数据。清洗完成任务增加“用于机器学习：核对数据版本”链接。
- 新菜单权限进入共享catalog（seed由catalog引用）；非破坏性的`db:register-datasets`注册脚本只新增菜单和OWNER关联，不修改普通角色现有权限。普通角色需OWNER明确分配新权限，SELF范围仍保留。

## 设计收敛与未完成项

当前schema随不可变清洗manifest保存及核验，尚未新增`wb_dataset_schemas`持久版本表或旧数据批量回填。没有静默修改已有manifest；GET仅核对兼容。后续M0治理版本和schema发布需要增量迁移。

profile只含缺失计数/结构，不包含客户值样例。logical_dtype根据已发布机器数值/日期列推导；ID字符串不自动数字化；业务role、单位、敏感级、available_at均待用户审阅。`verified_structural`仅证明已完成清洗合同与确认hash匹配，不证明业务标签/时点无泄漏；训练仍不可用。

数据用途/留存政策编辑、到期/删除传播、完整统计适用检查、治理发布、机器值供训练解析、授权完整原件存档，以及M1实验/预算/独立训练池尚待开发。UI明确不开放训练；没有安装sklearn/torch或借办公Worker运行fit。未做本批生产只读版本核查/部署、浏览器账号全流程；不能把本批完成称为M0或总体产品完成。

## 验证与下一批

执行结果见[测试记录](ML_TEST_REPORT.zh-CN.md)。优先补M0 schema/用途/留存与真实浏览器验收，随后实现M1严格ExperimentPlan、适用性、独立ML任务合同和首条监督学习闭环；继续复用现有Console身份/签名/账本，不引入第二套登录系统。

本轮最终复测：调度专项4 passed / 1 PG条件skip（126.62秒）；独立真实PG调度专项1 passed / 4 deselected（51.47秒），覆盖最终SQL公平排序与角色边界，集群已关闭；原清洗PG单项重试1 passed（115.17秒），原批次失败仍保留。最终Console lint、Nest数据桥接4项、隔离Nest build及目标Ruff通过。修复Datasets未定义hasPerm：按experiments:read绑定权限选择器；Next最终结果见精确交接，不能沿用旧27页构建结果。扫描公平性还覆盖默认60秒周期下重试到点与新版本竞争。M0/M1/M2状态保持未整体完成。

最终隔离Next production build通过（exit0，28页，包含datasets与experiments），目录.test-runs/ml-web-build-b56bb40eaab44a51a7b4219112c713d9；日志.test-runs/ml-2131/next-build-final.log。已修复Datasets中未定义hasPerm，保留权限判断，未跳过类型检查。最终lint/Ruff/Nest数据4项/独立Nest build通过。失败历史、PG专项和CLI周期证据均保留；本轮浏览器业务链、真实LLM、业务容器训练、原件完整包复跑为NOT_RUN，不把构建或源码存在当作M0-M2验收。所有本次PG集群已关闭，周期测试子进程已回收，未启动常驻服务或部署生产。


## 2026-10-15正在续跑M0–M2
当前增量、失败证据和待验证项见[10月15日续跑记录](ML_CONTINUATION_20261015.zh-CN.md)。新增代码仍在验证，M0/M1/M2不标整体验收通过，生产训练关闭。旧段落是历史状态。

# 2026-10-15 遗留收尾增量

最新实现、真实验收及环境失败边界见 [ML_REMAINING_20261015](ML_REMAINING_20261015.zh-CN.md)。本轮闭合真实规划到训练/test、报告生成及实际取消/崩溃恢复；M0–M2 仍未整体完成，生产训练未启用。

