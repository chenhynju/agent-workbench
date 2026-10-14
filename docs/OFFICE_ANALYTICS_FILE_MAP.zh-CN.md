# 办公与分析 Agent：逐文件设计及前端页面说明

日期：2026-10-12。配套 OFFICE_ANALYTICS_DESIGN.zh-CN.md。下述所有“新增”均为拟定路径，本轮不创建实现文件。这里只新增本文档；未修改任何 Python/TypeScript 业务代码、schema、依赖或部署。

路径基准 D:/appspace/agent-workbench。代码审查确认现有文件；表中“改”表示将来需要改造，“新”表示当前无此实现。所列是本方案的实现范围，不代表仓库所有文件都要修改。不为每个 UI 小动作创建后端微服务。

## 1. 文件组织与调用链

API=/console/apps/api/src；WEB=/console/apps/web/src；RENDER=/console/apps/artifact-renderer/src；CONTRACT=/console/packages/workbench-contracts/src。这些缩写只用于下面路径表，展开后为仓库内具体路径。

分析链：WEB pages→API workbench.controller→execution-client→app/http/tasks.py→repositories→app/worker.py→workflows/analytics.py→analytics/plan.py→tools/registry.py→execution/broker.py→sandbox runner→results/artifacts→事件→UI。

办公文件链：office page→同一任务服务→workflows/office.py→office/deck.py 或 workbook.py→broker→Node PPT 构建或 Python Excel 构建→LibreOffice QA→成果版本→预览/修订。

会议链：office/meeting UI→API calendar.controller→calendar.service→OAuth/adapter 忙闲→draft→approvals.service→专用 outbox→calendar.worker→adapter 创建/查询→receipt→signed internal delivery→app/http/receipts.py→work item。

保留 app/graph.py、旧 /agents 和旧 Run v1/v2 的类型。新前端用独立 contracts，不能把 AgentReport 扩展成包含所有产物的任意 JSON。

## 2. 现有 Python 文件改造

| 文件 | 变更 | 职责/接口变化 | 关联 |
| --- | --- | --- | --- |
| app/api.py | 改 | 保留旧 API；注册新 tasks/assets/results/receipts 路由；启动校验按 capability，不因可选日历缺配置关闭全服务 | http/*、security |
| app/graph.py | 保留，兼容改 | 原报告 graph 仅 v1/v2；通过 dispatcher 分发，不承载新的分析/办公全部代码 | workflows/registry |
| app/worker.py | 改 | workflow registry；claim_epoch；子任务调度；通用终态映射；waiting_input/approval 恢复；sandbox unknown 不重复提交 | execution、repositories |
| app/runtime.py | 改 | 保留 SQLite 单 worker lock；新增能力/执行环境检查；不直接管理远端计算进程 | execution/broker |
| app/db.py | 改 | 保留旧兼容；新仓储使用明确 PG 连接与 scoped transaction，不继续堆 SQL 字符串替换 | repositories |
| app/store.py | 改 | 旧 schema 兼容；检查新迁移版本；event_seq/结构化事件入口委托仓储 | migrate、events repository |
| app/migrate.py | 改 | 按有序版本迁移；新 RLS/FK/index/角色 grant；管理员角色运行；旧版本拒绝不支持状态 | migrations |
| app/security.py | 改 | 路由→action 显式白名单；任务/资源范围；区分用户 bridge 和内部服务回执身份；禁止 GET 自动获得一切读取权限 | http、policy |
| app/providers.py | 改 | 支持新工作流模型配置快照、结构化响应与工具列表；不携带沙箱/日历秘密 | agent_loop、contracts |
| app/usage.py | 改 | 延续模型预留结算；添加任务/工作项预算接口，供工具 ledger 聚合；不跨事务持网络连接 | budget、tools |
| app/search.py | 保留/小改 | 继续供资料搜索；结果映射资料资产/引用；本轮非任意网页抓取器 | office/source context |
| app/telemetry.py | 改 | run/revision/work_item/job/action_id/epoch 标签、脱敏事件、禁止原始数据/签名 URL | 所有执行组件 |
| app/operations.py | 改 | 提供沙箱/渲染/动作回执积压、队列年龄与清理状态摘要 | ops repositories |
| app/monitor_rules.py | 改 | 新增 executor 离线、渲染失败、unknown 回执、对象清理异常规则 | operations |

app/import_sqlite.py、app/static/index.html 不作为新场景主入口；保留旧兼容，不扩大为新生产特性。app/__init__.py 保持包入口。

## 3. 新增 Python 业务文件

所有输入/输出使用 Pydantic contract 与类型化结果；各 package 需要 __init__.py（空包标记，无业务），具体包括 contracts、http、repositories、workflows、tools、execution、analytics、office、storage、skills、migrations。这些包的 __init__.py 不聚合有副作用的初始化。

### 3.1 契约、HTTP 与仓储

| 文件 | 主要接口（设计） | 输入→输出与职责 |
| --- | --- | --- |
| app/contracts/tasks.py | TaskSpec/TaskRevision/WorkItem/Event/Question | 目标+资源引用→规范任务；定义 v3 状态与预算；不接受客户端 tenant |
| app/contracts/data.py | DatasetSchema/AnalysisSpec/AnalysisResult/ChartSpec | 数据版本、操作计划、指标/图数据契约；Decimal 与单位策略 |
| app/contracts/office.py | DeckSpec/WorkbookSpec/MeetingSpec | 文档与会议规范；会议仅 proposal，无凭据 |
| app/contracts/execution.py | ExecutorJob/Receipt/ArtifactManifest | 外部执行器与成果回执 schema；limits/hash/epoch/版本校验 |
| app/http/tasks.py | create/list/detail/answers/revise/cancel/retry/events | 任务 HTTP 编排；幂等/版本；unknown外部动作禁止盲重试；不直接运行模型 |
| app/http/assets.py | initialize_upload/finalize/status/list_assets/list_datasets/preview | 上传 ticket、校验状态、分页列表与数据预览；不返回任意对象 key |
| app/http/results.py | analysis/artifact_versions/artifact_manifest/download_ticket | 权限过滤结果/验证/下载；latest_available仅指已验证成果；预览引用绑定版本 |
| app/http/receipts.py | receive_action_receipt | 仅内部服务身份；去重日历回执；更新 work item |
| app/repositories/tasks.py | create_revision/claim/transition/save_question | PG scoped 事务、幂等、CAS/epoch；查询可见性 |
| app/repositories/events.py | append/list_after | 单调 event_seq，分页回放，保留旧 stage/detail |
| app/repositories/assets.py | create/finalize/link/get_visible | 上传/文件版本/数据引用及 task-assets FK；下载权限基础 |
| app/repositories/results.py | persist_analysis/publish_artifact | 结果对象/manifest/lineage/版本 CAS；生成与验证分开 |
| app/repositories/execution.py | job/tool_call/inbox transitions | job 租约、工具调用和回执去重；未知状态与对账记录 |

### 3.2 工作流与工具

| 文件 | 主要接口（设计） | 输入→输出与职责 |
| --- | --- | --- |
| app/workflows/registry.py | resolve(kind,version) | 固定版本→工作流；旧 v1/v2、新 v3 并存 |
| app/workflows/state.py | WorkflowState/WorkItemResult | 任务/依赖/问题/产物引用；只存可恢复引用，避免 checkpoint 存整表 |
| app/workflows/agent_loop.py | next_action/apply_observation | 有界模型→工具→观察循环；预算/取消/澄清/有限修复 |
| app/workflows/analytics.py | build_analytics_graph | profile→clarify→plan→execute→validate→publish |
| app/workflows/office.py | build_office_graph | 文档大纲/文件制作/QA；会议形成 proposal 并等待控制面回执 |
| app/workflows/combined.py | build_combined_graph | 分析后分发 Excel/PPT；会议独立依赖；部分成果与父状态 |
| app/tools/registry.py | list_tools/dispatch | 工具 schema、版本、输出上限、任务资源权限，拒绝未知工具 |
| app/tools/policy.py | authorize(action,context,args) | 用户∩组织∩任务∩工具范围；确定性策略，无 LLM 权限判定 |
| app/tools/analysis_tools.py | profile/analyze/chart | 已审核 Python 操作→执行 job；不在 Worker 主进程计算不可信文件 |
| app/tools/office_tools.py | build_deck/build_workbook/validate | 文档 Spec→生成/QA job→manifest |
| app/tools/calendar_tools.py | freebusy/propose/read_receipt | 调控制面受限内部日历接口；无法直接创建事件，token 不入参数 |
| app/execution/broker.py | submit/poll/cancel/reconcile | 跟独立 executor 通信；重复提交复用 job_id；epoch 校验 |
| app/execution/workspace.py | stage_inputs/collect_outputs | 映射逻辑 artifact/asset ref→只读输入；路径归一/输出大小验证 |
| app/execution/budget.py | admit/charge/check_deadline | 模型、工具、时间/资源预算；费用估算/未知不装零 |
| app/execution/runner.py | execute_job | 独立执行节点入口；允许 command profile；清理/进程树超时/回执；无主库凭据 |

### 3.3 数据、办公、存储、Skill

| 文件 | 主要接口（设计） | 输入→输出与职责 |
| --- | --- | --- |
| app/analytics/ingest.py | inspect/normalize | CSV/XLSX（P1 Parquet）→规范数据/来源 recipe；编码/格式/限额 |
| app/analytics/profile.py | profile_dataset | schema/空值/重复/取值/类型候选；概要脱敏、样本标注 |
| app/analytics/plan.py | validate_plan/compile_plan | AnalysisSpec→审核操作与可导出脚本；字段/单位/Join 校验 |
| app/analytics/operations.py | run_operations | NumPy/pandas 执行过滤、聚合、日期、Join；确定性指标 |
| app/analytics/charts.py | render_chart | ChartSpec+结果表→PNG/净化 SVG/PDF；Matplotlib Agg/seaborn；固定字体 |
| app/analytics/validate.py | validate_result | 指标对账、行数变化、空分母、样本/统计限制；不只交模型评审 |
| app/analytics/codegen.py | propose_code/check_code/repair | P1 自定义 Python 和有限 traceback 修复；静态检查只是前置，不替代沙箱 |
| app/office/deck.py | plan_deck/prepare_render_job | 资料/metric refs→DeckSpec；调用 Node renderer job，不 Python 手造 PPTX |
| app/office/workbook.py | create/edit/check | WorkbookSpec→XlsxWriter/openpyxl；受支持编辑/公式引用/缓存验证 |
| app/office/recalculate.py | recalc_workbook | 隔离 LibreOffice profile→重算副本、错误回执；不修改原文件 |
| app/office/render.py | render_office | 文档→PDF→页图/预览 manifest；headless、无网络、超时 |
| app/office/quality.py | validate_office | 文件结构、引用/指标、几何/字体、渲染与视觉辅助检查 |
| app/storage/objects.py | issue_ticket/head/read/write | 私有对象存储封装；限定 key/大小/时间；主 key 不送执行器 |
| app/storage/lifecycle.py | cleanup_expired/reconcile_orphans | outbox/manifest 引用检查→分阶段清理；活跃任务保护、删除回执 |
| app/skills/catalog.py | load_snapshot/resolve_skill | 控制面已发布快照+hash→精选 Skill；撤回检查、版本固定 |
| app/skills/validate.py | validate_package | 目录/schema/依赖/引用/工具能力/来源检查；不自动执行脚本 |
| app/skills/evaluate.py | run_suite/compare | 固定数据和任务→指标/失败/费用/版本差异，沙箱运行 |
| app/migrations/v004_workbench.py | upgrade | 新任务、文件、数据、成果、job、RLS/FK/索引；旧 v1/v2兼容 |

executor 复用 analytics/office 纯计算代码，但通过独立镜像/入口启动，无需复制另一套算法。可信控制服务不能 import runner 后在自身进程执行 generated code。

## 4. TypeScript 共享契约与文档渲染器

Python 的 Pydantic JSON Schema 作为任务/文档/数据契约源；构建阶段生成 JSON Schema 快照与 TS 类型；日历 provider 机密模型不进入共享包。前后端 runtime 用 schema 校验，不能只有 TS 编译时类型。

| 文件 | 状态 | 职责 |
| --- | --- | --- |
| CONTRACT/index.ts | 新 | 导出非敏感公开类型/校验器 |
| CONTRACT/tasks.ts | 新/生成 | TaskSpec、Revision、状态、Question、Event、WorkItem |
| CONTRACT/data.ts | 新/生成 | Dataset、AnalysisSpec/Result、ChartSpec |
| CONTRACT/office.ts | 新/生成 | DeckSpec、WorkbookSpec、MeetingSpec |
| CONTRACT/artifacts.ts | 新/生成 | Manifest、lineage、validation、版本 |
| CONTRACT/validators.ts | 新 | schema runtime 验证；固定契约版本；错误路径 |
| RENDER/main.ts | 新 | 受限 CLI：读规范 JSON→调用 builder→写输出 manifest；无公开 HTTP |
| RENDER/deck-builder.ts | 新 | PptxGenJS→可编辑文本/表/形/图；标准图表原生 |
| RENDER/layouts.ts | 新 | 固定模板布局、尺寸/字体/边距、文本测量 |
| RENDER/themes.ts | 新 | 品牌变量、字体/配色；拒绝任意脚本模板 |
| RENDER/charts.ts | 新 | ChartSpec→PPT 标准图表或受控图片引用；不重算指标 |
| RENDER/validate.ts | 新 | 输入、引用、布局、素材路径/大小验证；renderer 输出需 Python QA 再验证 |

新增 package.json/tsconfig 属构建配置，实际依赖版本实施时验证锁定。根 pnpm-workspace.yaml 明确包括 apps/* 与 packages/*；不假设 package.json workspaces 就让 pnpm 自动发现包。

## 5. 现有 NestJS TypeScript 改造

| 文件（API 基准） | 变更 | 设计 |
| --- | --- | --- |
| app.module.ts | 改 | 注册 Workbench/Calendar/Skills/Templates 模块；保持全局身份 guard |
| main.ts | 改 | body/file 限额、契约错误映射、认证下载与长轮询边界；不把 API timeout 改成无限 |
| modules/agents/agents.service.ts | 改 | 旧请求签名复用到 common execution client；旧路径仍白名单；不把任意 path 当代理 |
| modules/agents/agents.controller.ts | 兼容 | 旧报告接口不变；不混入会议 approve |
| modules/usage/usage.service.ts | 改 | 控制面 chat + Python ledger 来源分明的汇总，partial/errors 标识 |
| modules/usage/usage.controller.ts | 改 | 场景/来源过滤与统一结果契约，旧字段兼容 |
| modules/ai-catalog/ai-catalog.controller.ts | 改 | 可用配置、能力与价格状态；不泄漏 envKey/secret；Agent/Playground目录对齐 |
| common/decorators/permissions.decorator.ts | 复用 | 新能力权限声明；本文件原则上不需改行为 |
| common/guards/permissions.guard.ts | 复用/验证 | 权限点判断；资源访问还需服务层范围检查 |
| common/guards/org-context.guard.ts | 复用 | tenant、成员、data scopes 来源；不相信请求 body tenant |
| prisma/prisma.service.ts | 复用/必要改 | 新控制表 withOrg/withOrgUser；RLS、新 outbox 事务支持 |
| modules/realtime/collaboration.gateway.ts | 保留 | 旧组织 presence；不广播私有任务详细内容到组织房间 |

Prisma prisma/schema.prisma 添加连接/凭据/动作/审批/回执/目录模型；scripts/enable-rls.ts、seed.ts 的权限/菜单、TRUNCATE 注册与 scripts/prepare-agent-db.ts 同步。生产不执行 destructive seed，改用非破坏初始化迁移/脚本。迁移路径 prisma/migrations/<实际时间戳>_office_analytics/migration.sql，时间戳不在设计阶段伪造。

## 6. 新增 NestJS TypeScript 文件

每个目录以 module.ts 注册职责。下面逐文件列出；权限和资源检查在服务端，前端 hasPerm 只是交互提示。

### 6.1 Workbench 与内部执行桥

| 文件（API 基准） | 职责/输入→输出 |
| --- | --- |
| common/services/execution-client.ts | 白名单内部 HTTP、HMAC/nonce/trace、固定 payload hash/超时；用户/服务身份分开 |
| modules/workbench/workbench.module.ts | 组织 WorkbenchController/Service/ExecutorBridge |
| modules/workbench/workbench.controller.ts | 公开任务、回答、修订、取消、事件和能力入口；权限注解 |
| modules/workbench/workbench.service.ts | 身份+data scope→Python调用；TaskRef/幂等键/错误转换；不维护第二套任务状态 |
| modules/workbench/dto/workbench.dto.ts | 目标/资源/修订参数校验；禁止可写 tenant/actor/存储 key |
| modules/workbench/assets.controller.ts | 上传初始化/finalize/asset/dataset preview 入口 |
| modules/workbench/artifacts.controller.ts | manifest/预览/短期下载；鉴权缓存与版本 |
| modules/workbench/executor-bridge.controller.ts | Python→控制面 internal freebusy/proposal；服务身份、task ref授权验证 |
| modules/workbench/receipt-delivery.service.ts | calendar receipt outbox→Python；去重/重试/同步回执；不直接重建会议 |
| modules/workbench/stream.controller.ts | P1 SSE；Cookie身份、任务可见性、after_seq回放、断线/撤销；首版可不创建 |

### 6.2 日历与会议

| 文件（API 基准） | 职责/接口 |
| --- | --- |
| modules/calendar/calendar.module.ts | 连接/会议/适配器/动作worker注册 |
| modules/calendar/calendar.controller.ts | 连接列表/OAuth/断开；候选、会议草稿/查询/修订、批准和对账 |
| modules/calendar/calendar.service.ts | MeetingSpec、授权资源、忙闲/候选业务；read结果去敏感 |
| modules/calendar/calendar-oauth.service.ts | state/PKCE/callback、scope/账号归属、refresh/revoke |
| modules/calendar/calendar-credentials.service.ts | 凭据加密存取/密钥版本/轮换；日志/DTO不输出秘密 |
| modules/calendar/approvals.service.ts | 版本/参数hash/政策/过期/审批者验证；批准+outbox原子事务 |
| modules/calendar/calendar-actions.service.ts | draft/recheck/dispatch/unknown状态；幂等与etag，唯一外部写入口 |
| modules/calendar/calendar.worker.ts | 独立进程入口，claim outbox/lease/dispatch/回执；不启动web监听 |
| modules/calendar/reconciliation.service.ts | 查询provider真实状态、处理unknown、回执同步/失败分类 |
| modules/calendar/slots.ts | timezone/工作时间/忙闲交集/候选排序；确定性，无模型日期计算 |
| modules/calendar/dto/calendar.dto.ts | 创建/修改/审批/候选schema，IANA时区与参加人约束 |
| modules/calendar/adapters/calendar-adapter.ts | 能力接口：freebusy/create/get/update/cancel/conference/resources |
| modules/calendar/adapters/google-calendar.ts | P0 Google实现；固定event ID/回执/单项错误；能力限制 |
| modules/calendar/adapters/microsoft-calendar.ts | P1 Graph实现；transactionId/online meeting/资源差异；不假装完全兼容 |

Calendar Worker 进程的 Nest application context 只加载必要模块；使用同一可信日历服务层。外部请求永远在事务外，状态/回执在事务内。

### 6.3 模板与 Skill

| 文件（API 基准） | 职责 |
| --- | --- |
| modules/templates/templates.module.ts | 注册模板目录服务 |
| modules/templates/templates.controller.ts | 类型/模板/品牌能力与版本列表；P1管理员发布入口 |
| modules/templates/templates.service.ts | package hash/资源对象/许可/支持范围；发布快照 |
| modules/skills/skills.module.ts | Skill目录及发布服务 |
| modules/skills/skills.controller.ts | 列表/详情/版本草稿/评测请求/发布/撤回；动作权限分开 |
| modules/skills/skills.service.ts | 内容hash、owner、许可、依赖、固定版本；不在控制API执行scripts |
| modules/skills/skill-release.service.ts | eval结果/审批→发布，失败禁止release；回退与撤回状态 |

P0精选 Skill 可由受控打包过程部署，先不开放上述P1发布写入口；目录/版本读取仍需要。新权限点建议 workbench:read/create/manage、asset:read/upload、artifact:read、analysis:use、office:use、calendar:connect/read、meeting:propose/approve/manage、skill:read/manage/release、template:manage。组织 OWNER 不意味着自动拥有任意第三方账号访问权限。

## 7. 前端页面逐页设计

以下页面为 WEB 下实际拟定路径；page.tsx 只编排布局、URL参数与hooks，不写解析/计算/供应商调用。表内“接口”省略 /api/v1。

| 页面文件 | 路由与目的 | 布局、操作与状态 | 核心接口 |
| --- | --- | --- | --- |
| app/(app)/workbench/page.tsx | /workbench 总入口 | 目标输入+文件+办公/分析/组合选择；可用性；最近成果；空/无权限/服务不可用 | capabilities/tasks/assets |
| app/(app)/office/page.tsx | /office 办公工作台 | PPT/Excel/会议标签；模板、页数、语言、时区；必要字段；成果例；会议无连接提示 | capabilities/templates/tasks/connections |
| app/(app)/analytics/page.tsx | /analytics 分析工作台 | 数据选择/上传；自然语言目标；字段概要；图类型可选；不强制PPT/会议 | assets/datasets/tasks |
| app/(app)/workbench/tasks/page.tsx | /workbench/tasks 任务列表 | 类型/状态/日期过滤、分页；部分完成；取消/重试授权；列表不暴露原始数据 | tasks GET |
| app/(app)/workbench/tasks/[id]/page.tsx | 任务详情 | 下一步/问题、工作项进度、成果卡、会议草稿、错误和费用；timeline次级；刷新不丢未提交回答 | task/events/answers/revisions/cancel |
| app/(app)/datasets/page.tsx | /datasets 数据集 | 名称/来源/大小/状态/敏感级别/版本；上传、过期、扫描失败 | assets/datasets |
| app/(app)/datasets/[id]/page.tsx | 数据质量与预览 | Sheet/字段/单位/空值/重复/样本预览；映射/口径答复；筛选有行数上限 | dataset/preview/answers |
| app/(app)/workbench/tasks/[id]/analysis/page.tsx | 分析结果 | 指标卡、图表、绘图数据、方法/限制/recipe；自然语言修订；下载复现材料；没有结果/部分验证 | analysis/artifacts/revisions |
| app/(app)/artifacts/[id]/page.tsx | 成果统一预览 | 版本选择、lineage、验证与下载；按type切PPT/Excel/图；签名过期可刷新授权 | artifact manifest/download |
| app/(app)/meetings/page.tsx | 会议/动作列表 | 草稿/待批准/已建/未知/失败；真实事件状态；参加人接受状态区分 | meetings GET |
| app/(app)/meetings/[id]/page.tsx | 会议安排/审批 | 连接账号、双方时区、候选/未知空闲、参与人、通知范围；批准按钮绑定版本；事件回执/对账/改期 | candidates/meeting/approve/reconcile |
| app/(app)/settings/connections/page.tsx | 连接设置 | Google/Microsoft能力、授权scope/过期/撤销；账号归属；按钮跳OAuth | calendar-connections |
| app/(app)/settings/connections/callback/page.tsx | OAuth结果 | 成功/拒绝/state无效/账号冲突；返回原任务；仅结果ID，URL不带token | connection GET |
| app/(app)/templates/page.tsx | 模板目录 | PPT/Excel类型、缩略图、品牌变量、支持范围；使用模板建任务 | templates/capabilities |
| app/(app)/skills/page.tsx | 能力目录 | 做什么/需要什么/可交付什么/当前版本；不可用原因；不把技术工具名当产品文案 | skills/capabilities |
| app/(app)/skills/[id]/page.tsx | 能力说明/P1发布 | 使用示例、限制、版本/评测、回退；管理员才看发布操作 | skills/versions/evals |

现有页改造：
- app/page.tsx：已有身份默认到 /workbench；无身份仍登录；旧 /agents deep link 有效。
- app/(app)/dashboard/page.tsx：增加真实成果/任务摘要，不新增另一套统计真相。
- app/(app)/usage/page.tsx：分模型/搜索/执行/存储，按分析/办公/旧调研过滤；未知/部分失败不显示为0。
- app/(app)/agents/page.tsx：保留旧报告流程，仅增加转到办公的显式任务入口；不改变历史报告批准语义。
- app/(app)/agents/operations/page.tsx：扩展沙箱/渲染/回执监控。
- app/(app)/layout.tsx：复用身份/组织，租户切换清除所有新任务/资产请求及本地draft；新页面权限。
- components/Sidebar.tsx：工作台、办公、分析、数据集、成果/会议；设置收纳连接/模板/Skill；保留组织管理。
- lib/agents.ts：只服务旧流程；不要扩成万能类型。
- store/auth.ts：复用Cookie身份，新权限点由服务端下发；不在localStorage保存OAuth或存储token。

产品设计补充：PPT预览不是在浏览器直接运行PowerPoint；Excel预览不是完整在线Excel编辑器。首版页级/范围级自然语言修订，下载原生文件编辑。前端明显标注未验证、部分编辑能力与预览样本。

## 8. 前端组件、hook与TS工具文件

### 8.1 hooks/lib/store

| 文件（WEB 基准） | 职责 |
| --- | --- |
| lib/workbench-api.ts | 类型化任务/资产/数据/成果调用；调用现有lib/api.ts；AbortSignal/版本头/幂等键 |
| lib/calendar-api.ts | 连接/会议/候选/批准/对账；禁止生成供应商请求或持token |
| lib/workbench-types.ts | 从共享contracts导出前端view types；无复制状态枚举 |
| lib/task-status.ts | 任务/工作项/成果/动作各自中文标签/颜色/合法按钮提示 |
| lib/formatting.ts | 用户时区、货币、精度、未知值；不根据locale偷偷转换币种 |
| hooks/use-task.ts | 详情/工作项/回答/取消；组织+任务+revision请求隔离 |
| hooks/use-task-events.ts | after_seq增量轮询、退避、隐藏页暂停、断线回放；P1 SSE |
| hooks/use-upload.ts | ticket→PUT→finalize→scan状态；取消/重复/过期/限额，进度 |
| hooks/use-artifact.ts | version manifest/预览/下载授权刷新；过期/撤销状态 |
| hooks/use-calendar.ts | capabilities/连接/候选/草稿批准；版本冲突与busy变化 |
| store/workbench.ts | 仅表单draft和显示偏好，服务端状态由hooks；tenant切换清理；敏感文件内容不持久化 |

### 8.2 共用组件

| 文件（WEB 基准） | 职责与交互 |
| --- | --- |
| components/workbench/TaskComposer.tsx | 目标、场景、输出类型、必要默认值、预算摘要；提交校验 |
| components/workbench/AssetUploader.tsx | 拖拽/格式/限额/扫描状态；不会上传后立即报告可用 |
| components/workbench/ClarificationPanel.tsx | 问题/选项/影响、回答版本；过期问题提示 |
| components/workbench/WorkItemList.tsx | 分析/文件/会议各自状态、可用成果与阻塞原因 |
| components/workbench/TaskTimeline.tsx | 用户可理解的步骤；内部日志次级脱敏 |
| components/workbench/RevisionComposer.tsx | 基于当前版本的自然语言修改；冲突防止覆盖 |
| components/workbench/ArtifactCard.tsx | 文件类型、版本、验证、预览、下载；unknown不显示完成 |
| components/workbench/CostSummary.tsx | 来源成本、估算/未知、预算；供应商账单边界 |

### 8.3 数据与分析组件

| 文件（WEB 基准） | 职责 |
| --- | --- |
| components/analytics/DatasetProfile.tsx | 字段、质量、抽样与数据规模，映射确认 |
| components/analytics/DataPreview.tsx | 分页Sheet/字段/行；虚拟滚动，禁止加载整表到浏览器 |
| components/analytics/AnalysisPlan.tsx | 口径、筛选、聚合/Join假设；可修改必要条件 |
| components/analytics/MetricCards.tsx | 指标值/单位/精度/来源；NA解释 |
| components/analytics/ChartGallery.tsx | 图片/可选交互图、图数据与抽样说明；hover不改变统计结果 |
| components/analytics/ProvenancePanel.tsx | 数据/recipe/环境/种子/方法与代码下载 |

交互图P1可以用浏览器绘图库渲染同一ChartSpec/数据；PNG/SVG/PDF科学图仍由Python产生。不要两套后端/前端各算指标。

### 8.4 办公与会议组件

| 文件（WEB 基准） | 职责 |
| --- | --- |
| components/office/TemplatePicker.tsx | 可用模板、支持元素、版本和品牌选项 |
| components/office/DeckOutline.tsx | 大纲/slide_id/素材和指标引用，修改后新revision |
| components/office/DeckPreview.tsx | 页缩略图+主预览+页级修改；旧/新版本切换 |
| components/office/WorkbookPreview.tsx | Sheet/范围/值/公式与验证；预览不是完整Excel引擎 |
| components/office/ValidationPanel.tsx | 渲染、公式、数字、字体/溢出检查；未验证项目显式列出 |
| components/calendar/ConnectionCard.tsx | provider账户/scope/能力/授权/断开；秘密不展示 |
| components/calendar/MeetingComposer.tsx | 时长、窗口、IANA时区、参加人、会议链接/房间（能力允许时） |
| components/calendar/SlotPicker.tsx | 候选、双方本地时间、unknown参加人、过期复查 |
| components/calendar/MeetingApproval.tsx | 实际外部动作范围/通知/参数hash版本；明确确认 |
| components/calendar/MeetingReceipt.tsx | event ID、状态、会议链接/资源/参加人响应、对账；不等同全员接受 |

继续复用 components/ui.tsx、PageHeader.tsx、lib/latest-request.ts；必要组件扩展不得导致旧页面表单行为回归。

## 9. Skill包与非代码资源

拟目录 skills/ 以下（项目内精选能力包，非用户全局Codex memory/skill文件）：
- skills/data-profile/SKILL.md：字段/质量澄清与隐私。
- skills/data-analysis/SKILL.md：分析方法、口径、缺数据、复现。
- skills/chart-design/SKILL.md：图类型、坐标/单位/抽样、避免错误表达。
- skills/spreadsheet-build/SKILL.md：新建/修改兼容矩阵、公式/验证。
- skills/presentation-build/SKILL.md：大纲、布局、品牌、指标引用、视觉QA。
- skills/meeting-schedule/SKILL.md：授权、时区、忙闲未知、审批和回执。

各包 manifest.json、references/requirements.md、evals/cases.jsonl（脱敏）及相关 assets/templates。脚本调用上述已审核工具，不重复复制一份算法。发布时这些是必须实测的资源，本轮未创建这些 Skill。

templates/ppt/{sales-monthly,project-update,training}/ 定义 theme/layout/schema/example；templates/xlsx/{sales-summary,budget,task-tracker}/ 定义 sheet/formula/style/spec。内置中文字体许可确认，fonts/license 与版本记录。

contracts/json-schema/*.json：生成契约快照；schemas/compatibility.json：可支持格式/元素/公式/连接能力，UI从capabilities获取，不能硬编码多个不同矩阵。

## 10. 测试文件设计与需求映射

所有为后续实现拟定。新增测试验证行为与边界，不只是镜像实现；不在本轮运行测试或宣称结果。

### Python

| 文件 | 验证 |
| --- | --- |
| tests/test_workbench_contracts.py | Spec/schema、缺字段、Decimal、契约版本 |
| tests/test_workbench_workflow.py | 新状态/问题/修订/部分成功/旧v1v2兼容 |
| tests/test_workbench_security.py | tenant+SELF、签名action、内部服务回执、下载越权 |
| tests/test_assets.py | finalize、MIME/size/hash、扫描、路径/symlink/zip边界 |
| tests/test_analysis.py | 关键指标参考计算、缺失/日期/单位/Join放大 |
| tests/test_charts.py | 实际图数据/坐标/单位/采样和渲染，不只assert图片存在 |
| tests/test_office_artifacts.py | PPT/XLSX真实结构、指标引用、文字可编辑范围 |
| tests/test_formula_recalculation.py | 真实重算、错误和缓存；没有LibreOffice则门槛未验证而非mock通过 |
| tests/test_office_rendering.py | 页数/字体/溢出、实际PDF/PNG、模板覆盖 |
| tests/test_executor_recovery.py | job重复、epoch、Worker死亡、取消/unknown不盲重跑 |
| tests/test_skill_versions.py | 固定hash/version、撤回、依赖和评测 |
| tests/test_artifact_lifecycle.py | 孤儿/过期/活跃引用保护、授权撤销、保留清理 |

### TypeScript/API/渲染

测试runner实施时依据现有apps/api/package.json确定，以下文件放src相邻*.test.ts或test目录，不未经配置假设Jest存在。

| 文件 | 验证 |
| --- | --- |
| API/modules/workbench/workbench.test.ts | 公开→签名bridge、幂等/资源scope、不透传任意路径 |
| API/modules/calendar/slots.test.ts | IANA时区/DST/忙闲/未知资源与候选 |
| API/modules/calendar/calendar-actions.test.ts | approved hash、过期/撤销、复查、外部事务外调用 |
| API/modules/calendar/reconciliation.test.ts | 成功回执丢失、重复outbox/unknown核对，不重复邀请 |
| API/modules/calendar/calendar-oauth.test.ts | state/PKCE/scope、callback归属/重放/refresh |
| API/modules/workbench/receipt-delivery.test.ts | 重复/异步/签名回执与同步失败 |
| API/modules/skills/skill-release.test.ts | eval失败不能发布、旧任务版本保持 |
| RENDER/deck-builder.test.ts | 可编辑对象、标准图原生、模板/layout路径限制 |
| RENDER/validate.test.ts | 恶意素材引用、schema、文本/布局限额 |
| console/scripts/test-office-analytics.mjs | 新任务公开API、成果预览权限与旧流程回归；临时隔离环境 |

前端E2E拟 console/apps/web/e2e/{analytics,office,meetings,tenant-isolation}.spec.ts（四个文件），实施时引入/配置对应runner；覆盖实际上传/澄清/结果/页级修改/会议批准/撤销、租户切换取消旧请求、签名URL过期。模拟provider与真实测试日历验收分开报告。

## 11. 构建/迁移/部署配置设计

现有：pyproject.toml、requirements.lock、requirements.production.lock、console/pnpm-lock.yaml、console/pnpm-workspace.yaml、console/package.json、compose.backend.yaml、compose.production.yaml、Dockerfile、Dockerfile.console；实施时只按新增组件改，锁文件由实际工具生成。

拟新增：Dockerfile.executor、Dockerfile.artifact-renderer、executor.policy.yaml、contracts/build-schema（脚本实现位置实施时定）、console/apps/artifact-renderer/package.json 与 tsconfig.json、console/packages/workbench-contracts/package.json。

calendar Worker独立启动脚本在apps/api/package.json，使用专用application context；沙箱broker/executor独立进程和角色，不给业务容器Docker socket。secret在部署私有配置，示例env只占位。

迁移顺序：先备份→控制面新表/权限→执行面v004/RLS→契约/能力读取→新Worker v3→灰度开启新页面→旧任务回归→试点验收。回退不能删除已写入的新状态；关闭新任务准入、保留查询、先处理在途外部动作再回退。

## 12. 首批实施清单与依赖图

1. 契约/状态/权限设计确认、配置用量整顿、兼容测试。
2. assets/repositories/storage、隔离executor、事件与任务页。
3. ingest/profile/plan/operations/charts/validate，分析页与Skill。
4. office/Node renderer/LibreOffice QA，PPT/Excel页与修改。
5. Calendar OAuth/slots/审批/outbox/回执，会议页与组合任务。
6. 增加自定义Python、多表、Microsoft、模板编辑、Skill发布；分别通过独立验收。

该清单足以分批实施，不能同时开几十个空模块再称平台完成。实施可合并体量很小的私有helper，但应保留表中的职责边界与契约，不在api.py、page.tsx或graph.py形成新的巨型文件。
