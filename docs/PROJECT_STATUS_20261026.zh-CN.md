# 项目状态与主要功能测试（2026-10-26）

本报告整理当前工作区实际代码与本轮复测。日期按北京时间。审计起点为`935b188`，开始时工作区无未提交改动；不代表生产环境已部署此版本。没有生产部署、生产迁移、权限变更或破坏性seed。

后续已完成数据分析/数据版本23个相关路由的实际生产API调用：115断言中103通过、12失败，归为治理用途执行、留存路由缺失及重放错误分类三组问题。真实模型规划→修订确认→清洗→四件套→版本及治理保存已通过；不能宣称生产治理合格。详细复现、覆盖矩阵和隔离补证见[专项接口验收报告](DATA_ANALYSIS_DATASETS_API_TEST_REPORT_20261026.zh-CN.md)。以下总体记录保留各项测试边界。

## 产品状态

| 模块 / 页面 | 当前代码能力 | 交付边界 |
| --- | --- | --- |
| 工作台 `/workbench`、办公 `/office` | 上传、任务规划、受控工具、Word/Excel/PPT/PDF/纪要/VBA源码交付、下载 | 受控办公试点；不执行VBA，不支持扫描PDF OCR或音频转写 |
| 数据分析 `/analytics` | CSV/XLSX清洗、追加/关联、去重/转换、方案修订确认、真实汇总与图表及四件套 | 静态分析快照；不承诺手改Excel后重新清洗或动态刷新 |
| 调研 `/agents`、运维 `/agents/operations` | Planner/工具/Writer/Reviewer流程、独立人工审批、持久任务与审计 | 真实供应商及浏览器完整流程须另验，不以demo或mock测试代替 |
| Playground `/playground` | 配置模型路由、会话、预算/用量和错误处理 | 模型必须已配置；当前回归不自动证明所有外部供应商可用 |
| 日历 `/calendar` | Google OAuth、本人会议/邮件提醒合同、确认与回执 | 外部OAuth、Google写入和实际邮件送达需单独验收 |
| 数据治理 M0 `/datasets` | 数据版本、v1 hash、schema、治理字段/用途、到期阻断与退役清理 | 浏览器期限编辑保存及到期/清理仍有历史验收缺口，不能标整体完成 |
| 监督学习 M1 `/experiments` | ExperimentPlan、确认冻结、回归/二分类/多分类、划分/训练内预处理、CPU任务、预算/租约、独立test与新批预测 | 生产训练禁用；分类及不同划分的完整浏览器业务验收尚不齐 |
| 无监督及归档 M2 | KMeans/PCA/IsolationForest、授权包、原件复跑与报告关联 | 历史KMeans/IsolationForest全链通过；PCA控制超时、报告冷启动复现及可见Agent交接仍有缺口 |
| 深度学习 M3 | 独立CPU表格MLP、Dummy/线性基线、验证选best、test/预测、epoch checkpoint与恢复协议 | 训练内核阶段；无公开Torch API/页面，持久任务恢复、完整包复跑未完成，无GPU/M4 |
| 组织与管理 | RBAC、成员/角色、API Key、用量、审计、组织RLS | 应用守卫和实际PG FORCE RLS分别验证，不能仅靠隐藏菜单证明隔离 |

## 本轮测试

测试日志位于`.test-runs/project-audit-20261026/`，为本地忽略目录。以下为实际结束结果；历史CI不算本轮通过。

| 检查 | 本轮结果 | 证据 |
| --- | --- | --- |
| Python主要功能全量回归 | FAIL：150 passed / 2 failed / 22 skipped，1650.08秒 | `python.log`；失败均为上传extract子进程50秒超时 |
| 全仓Ruff | PASS | `python -m ruff check .`，All checks passed |
| Nest服务/Playground回归 | PASS：8项 | `nest-tests.log`；含模拟上游，不是供应商现网验证 |
| 日历合同 | PASS：8项 | `calendar-tests.log`；不代表实际OAuth/收件 |
| 数据权限/签名 | PASS：5项 | `datasets-tests.log` |
| Nest隔离PG集成 | PASS：10项 | `nest-integration.log`；独立PG与模拟HTTP上游 |
| Python隔离PG/RLS/留存 | PASS：19项，416.96秒 | `postgres-rls.log`；临时集群已正常关闭 |
| API/Next lint | PASS | `console-lint.log` |
| 独立Nest/Next构建 | PASS | `api-build.log`、`next-build.log` |
| 公网只读可达性 | PASS：登录页、前端health、后端health | `public-readonly.log`；后端报告database/redis up，可达不代表业务验收 |
| 本轮独立CPU实际ML/Torch拟合 | PASS：当前提交质量CI attempt 2三个job全部成功 | run 38796615607；本机未fit，日志/工件下载遇TLS与连接中断，不冒称本轮已下载复核 |
| 本轮真实LLM/Google写入/邮件实收 | NOT_RUN | 不把模拟上游、合同检查当实际外部行为 |
| 本轮浏览器及MS Office/WPS视觉验收 | BLOCKED / NOT_RUN | 外置浏览器URL识别触发工具停止，另一次检测到Esc；内嵌浏览器当前无控制接口。未完成逐页覆盖 |

## 本轮问题与现网API结果

1. **本地复现：上传解析超时直接返回500。** `test_plan_review_confirm_idempotency_and_tenant_boundary`及`test_cancelled_plan_cannot_be_confirmed`都在上传CSV时，由`app/workbench/api.py:82`调用extract、`process.py`启动runner后50秒超时；异常为未处理`subprocess.TimeoutExpired`。这两项尚未走到方案确认/取消断言，因此不能据此断言方案幂等或取消逻辑错误。需要定位冷启动耗时并补超时错误处理；现网尚未复现，不改认证、不直接放宽生产超时凑通过。
2. **现网API登录成功，浏览器登录未验收。** 使用既有本地凭据，仅登录指定生产域名；没有在日志输出密码或JWT。Secure/HttpOnly Cookie、本人profile、Agent状态/运维/列表、Office能力/素材/任务列表、日历状态、聊天列表、用量、API Key列表、角色与审计接口正常；拒绝未登录访问、伪造组织及非法任务UUID。没有创建生产任务、发邮件、修改成员/角色或登出其他浏览器会话。
3. **能力限制：** 现网仅default模型配置有效，其余供应商未配置；Google配置存在但未连接。它们是明确限制，不因合同测试通过就记为可用。
4. **部署差异待确认：** 现网`GET /experiments/jobs`返回404，而当前本地控制器定义此路由；需核对生产版本/入口，不能当作已部署实验功能通过，也不能仅凭404断言越权。`/experiments/plans`没有GET列表定义，其404不是缺陷；`/datasets/versions`被当作非法UUID返回400，正确列表为`/datasets`；`/ai-catalog/models`、`/organizations`、`/auth/me`是首轮探测路径不匹配，不列为bug。日志保留便于审计。
5. **浏览器覆盖受阻：** 用户多次明确授权现网及外置浏览器测试。当前工具在读取Chrome页面时无法确认URL而强制停止；不是权限未授权。内嵌浏览器的ambient URL仅是上下文，不是可操作接口。插件目录检索未找到可控制此内嵌标签的已连接工具；未借助桌面自动化操作Codex界面来绕过限制。尚未完成全产品浏览器覆盖，不宣称验收通过。

## 历史证据与当前缺口

历史同代码核心提交`19ee946`的[CI 38795305537](https://github.com/chenhynju/agent-workbench/actions/runs/38795305537)：主回归152通过/22跳过、传统ML15通过、隔离Torch30通过。三类Torch模型和预测工件曾下载校验。分类macro-F1仅0.4/0.2912，只证明执行链路，不证明业务模型质量；不得升级为生产合格。

Office历史兼容测试只覆盖具名黄金样本及对应Microsoft/WPS版本，不外推所有客户文档，也不等于ML报告附件已通过双套件验收。当前本地源码与生产部署状态必须分开；旧生产文档不能视为2026-10-26实时健康结果。

优先顺序：先处理本轮复测失败；再关闭M0浏览器期限保存/到期及派生清理、PCA隔离池控制超时；补M1分类/时间实体业务验收、M2完整包与报告冷启动复现；M3继续接入受控任务与持久checkpoint后再开放用户入口。生产资源池资格、运维告警和生产启用是独立门槛。

相关交接：[M3实施状态](ML_M3_IMPLEMENTATION_STATUS.zh-CN.md)、[M0–M2精确遗留](ML_REMAINING_20261015.zh-CN.md)、[办公具名样本与发布记录](OFFICE_COMPLETION_REPORT.zh-CN.md)。
