# Office与机器学习后续实施：设计总索引

更新：2026-10-14。R2 Excel已上线，固定合成样本完成双环境功能、视觉与往返检查；R3已上线固定主题/普通源稿整理/计算值原生柱线图基础，完整品牌模板深化仍待实施。ML/PyTorch由独立对话推进，实际状态以其交接报告为准。办公阶段完成以hash绑定的Kingsoft WPS与Microsoft Office证据为准，客户文件不继承合成样本通过状态。当前发布与未通过项见[交付报告](OFFICE_COMPLETION_REPORT.zh-CN.md)。

测试人员从[测试执行手册](TESTER_MANUAL.zh-CN.md)开始；另开对话开发ML时从[机器学习实施设计与交接](ML_IMPLEMENTATION_HANDOFF.zh-CN.md)开始。后者收敛ML实际表名、API、文件和独立任务池，旧分册中的概念路径/泛称不能直接当成现有实现。

后续开发增加[Agent技术覆盖清单](AGENT_TECHNOLOGY_COVERAGE.zh-CN.md)，对照用户两张技术图片，区分已有、本批开发、计划和独立专项；不以技术数量替代业务及双Office验收。

## 1. 文档与实施顺序

1. [双办公环境验收标准](OFFICE_DUAL_ENV_ACCEPTANCE.zh-CN.md)：对Word／Excel／PPT一律生效，规定锁版本、功能／版式／往返保存与发布门槛。
2. [R2 Excel清洗与原生报表](EXCEL_CLEAN_REPORT_DESIGN.zh-CN.md)：数据结构、清洗计划、公式与原生图表、来源核对、页面／API／逐文件职责。
3. [R3 PPT模板与样式](PPT_TEMPLATE_DESIGN.zh-CN.md)：品牌模板、资料到大纲、原生对象、布局／样式编辑与兼容验收。
4. [R4 受控机器学习](CONTROLLED_ML_DESIGN.zh-CN.md)：表格任务、基线／候选、划分／防泄漏、独立评估、实验存档和执行隔离。
5. [R5 PyTorch训练与复现](PYTORCH_EXECUTION_DESIGN.zh-CN.md)：Dataset／DataLoader、模板训练、资源调度、checkpoint、预测和环境复现。

注意阶段命名：早期OFFICE_DATA_EXECUTION_DESIGN中R2曾合并Excel／PPT、R3/R4对应ML／PyTorch。本轮拆为上述R2–R5，以本索引为后续阶段编号依据；不改变早期已交付Word代码行为。

## 2. 基础决策

沿用Next.js／NestJS／FastAPI／PostgreSQL／现有Worker；Python负责计算与Office制作，Nest负责用户／组织／模板元数据／控制接口，Next负责计划审阅和成果。不得让两个服务同时拥有同一表或重复承担配额结算。

文件／数据版本／实验主数据归执行服务，使用版本化Python migration与API/Worker角色及FORCE RLS；品牌模板元数据归Console Prisma，使用Prisma migration与组织／用户GUC。两边仅保存opaque ID引用，跨服务创建／读取必须重验资源归属；没有跨库事务假设。

任务v3保持兼容；新阶段使用workflow_version=4、pipeline_version与严格payload.schema_version。初期仍可用PG claim调度，增加分阶段checkpoint与fencing token；隔离job执行不放在HTTP请求或Console事务内。没有依赖关系的模块可独立开发，但正式发布顺序不变。

成果状态：generated／prechecked／awaiting_compatibility／accepted／rejected。任务执行成功与成果正式验收分开；用户仍可下载明确标“待验收”的草稿，正式成果只有对应hash满足验收策略才显示accepted。发布页面不能把completed或HTTP200等同办公兼容通过。

## 3. 共用表与执行规则

新增执行表（完整字段见各分册）：dataset_versions、processing_plans、processing_steps、artifact_validation_runs、office_report_specs、experiments、experiment_candidates、dataset_splits、experiment_events；每主表有tenant／owner／created／状态／schema_version，子表继承父RLS。计划确认、checkpoint、费用预占与终态使用短事务；工具和模型调用在事务外。

执行过程：输入版本检查→画像→计划草稿→必要澄清→用户确认冻结→排队／预算预占→阶段执行→独立验证→成果登记→兼容验收→接受／拒绝。租约失效Worker凭旧fencing token不得写checkpoint、成果或结算；取消终止job进程组／容器，确认停止后才释放执行资源。

输入内容是数据，不能成为权限或工具指令。模型输出通过严格类型及资源校验；不执行任意Python／SQL／宏，不读取用户任意路径，不让模型替代业务授权。网络默认关闭，独立job无生产密钥，仅挂载被授权输入只读、输出目录可写；驱动／下载模型与普通任务分开。

幂等键作用域为组织＋用户＋动作＋payload hash；同键换参409；计划绑定输入hash、模板版本和模型快照。跨步骤独立输出路径，以提交manifest作为成果提交点，不用“目录里出现文件”推断成功。失败和取消也有脱敏记录，部分结果不冒充完整成果。

## 4. 基础文件与页面

拟新增（仅设计）：app/workbench/plans/{contracts,api,repository}.py；app/workbench/jobs/{contracts,executor,checkpoints,resources}.py；app/workbench/validation/{contracts,repository,office_policy}.py；app/migrations/office_data_v4.py。现有worker.py注册v4，runner.py维持v3兼容，process.py逐步转交资源隔离器。不要直接用SQLite字符串替换生成新的复杂PG migration。

Nest拟新增modules/workbench-plans/{controller,service,dto}.ts、modules/templates/{controller,service,dto}.ts、modules/experiments/{controller,service,dto}.ts；共享签名代理仍在agents.service.ts，扩展明确path/action allowlist。Prisma只增加模板域表；SQL/RLS与seed清单同步，禁止把全量seed用于生产升级。

前端拟新增/workbench/plans/[id]、/datasets/[id]、/experiments/[id]、/templates、/artifacts/[id]/validation；/office、/analytics沿用。DraftPlanReview.tsx、DatasetProfile.tsx、ValidationSummary.tsx、ArtifactVersions.tsx为共用组件，使用组织切换请求gate与权限控制，401重登、403说明、404统一资源不存在、409版本冲突、422输入问题、429预算／容量、502/503执行不可用。

候选权限agent:plan、dataset:read/create/manage、template:read/manage、experiment:read/train/manage、artifact:review，由产品角色实际授权后新增。确认门槛保留服务器检查，不靠按钮disabled；不能默认给现有reviewer训练或聊天权限。

## 5. 实施工作包与退出条件

- B0：锁定WPS／Microsoft目标环境、字体、10个起步兼容样本；把现有Word补做双环境验收。无已授权测试机器／软件时不安装或绕过授权，设计中保持pending，不虚构通过。
- B1：共用计划／版本／检查点／成果状态与资源隔离；租户拒绝、幂等、取消、崩溃恢复测试通过。
- B2：Excel一个销售月报闭环，脏数据与独立对账、两套件重算／修改／保存通过后发布。
- B3：PPT品牌模板与已核对Excel结果到汇报闭环，两套件对象编辑／布局／放映通过。
- B4：受控CPU表格实验，独立测试、防泄漏、预算和复现包通过；不自动上线预测服务。
- B5：PyTorch小型表格模板在专用执行环境验证，断点恢复、固定环境容差和导出重跑通过。

每批交付代码、migration、设计变更、测试证据与操作手册。所有验收目标是本项目定义的准入门槛，不是行业统一百分比或已达成SLA。

## 6. Console与页面规范路径

所有相对路径以D:/appspace/agent-workbench为根；分册Python路径逐项列明。以下为后续Console新文件的规范名称，分册中的modules简写均展开到console/apps/api/src/modules，不创建另一套独立项目。

| 路径 | 职责 |
| --- | --- |
| console/apps/api/src/modules/datasets/datasets.module.ts | 数据代理模块注册 |
| console/apps/api/src/modules/datasets/datasets.controller.ts | 画像／版本／预览控制器与权限 |
| console/apps/api/src/modules/datasets/datasets.service.ts | 执行服务签名代理，不持有Python域表 |
| console/apps/api/src/modules/datasets/datasets.dto.ts | 严格公开数据请求合同 |
| console/apps/api/src/modules/workbench-plans/workbench-plans.module.ts | 计划模块注册 |
| console/apps/api/src/modules/workbench-plans/workbench-plans.controller.ts | 草稿／修订／确认／执行路由 |
| console/apps/api/src/modules/workbench-plans/workbench-plans.service.ts | 上下文与资源范围／幂等代理 |
| console/apps/api/src/modules/workbench-plans/workbench-plans.dto.ts | 版本／hash／确认请求合同 |
| console/apps/api/src/modules/templates/templates.module.ts | 模板模块注册 |
| console/apps/api/src/modules/templates/templates.controller.ts | 模板管理／版本／验证权限 |
| console/apps/api/src/modules/templates/templates.service.ts | Prisma元数据、审计、对象存储引用 |
| console/apps/api/src/modules/templates/templates.dto.ts | 模板manifest与版本请求 |
| console/apps/api/src/modules/experiments/experiments.module.ts | 实验模块注册 |
| console/apps/api/src/modules/experiments/experiments.controller.ts | 实验／测试finalize／取消／恢复／导出 |
| console/apps/api/src/modules/experiments/experiments.service.ts | 签名代理与实验资源权限 |
| console/apps/api/src/modules/experiments/experiments.dto.ts | CPU／Torch公开合同 |
| console/apps/api/src/modules/artifact-review/artifact-review.module.ts | 办公验收模块注册 |
| console/apps/api/src/modules/artifact-review/artifact-review.controller.ts | hash绑定的证据／审核路由 |
| console/apps/api/src/modules/artifact-review/artifact-review.service.ts | 双环境政策与证据代理 |
| console/apps/api/src/modules/artifact-review/artifact-review.dto.ts | profile／case／结果与证据合同 |
| console/apps/web/src/app/(app)/workbench/plans/[id]/page.tsx | 草稿／确认／冲突／过期页面 |
| console/apps/web/src/app/(app)/datasets/[id]/page.tsx | 画像／异常／血缘／版本页面 |
| console/apps/web/src/app/(app)/templates/page.tsx | 组织模板与验收范围管理 |
| console/apps/web/src/app/(app)/experiments/new/page.tsx | 数据／目标／划分／算法／预算向导 |
| console/apps/web/src/app/(app)/experiments/[id]/page.tsx | 进度／指标／checkpoint／复现包 |
| console/apps/web/src/app/(app)/artifacts/[id]/validation/page.tsx | WPS／Microsoft证据与验收状态 |

共用组件放console/apps/web/src/components/workbench；Excel专用放components/data，PPT放components/presentation，ML／Torch放components/experiments；具体组件名由各分册列出，文件扩展.tsx。公开类型放console/apps/web/src/types/{data,presentation,experiment,torch-experiment}.ts。仅有设计文档，本轮未创建这些业务文件。
