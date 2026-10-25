# M0桥接最终交接状态

2026-10-26：现网数据接口实测115项，103通过12失败，聚合3类问题；数据守卫/体验修复与窄留存迁移已准备但未上线，见[修复交接](DATA_UX_FIX_20261026.zh-CN.md)。算法扩展CI通过不能替代M0生产用途/到期清理或浏览器验收。

2026-10-15最新补录：新隔离fixture已登录成功，同账号正常及快速A/B/A切换通过，截图`.test-runs/m0-fast-aba-20261015.png`；此前一次fixture登录500未复现，根因未确认。期限编辑保存未验证成功，到期与派生清理场景仍不能标通过。最新证据和剩余门槛见[M3首批实施状态](ML_M3_IMPLEMENTATION_STATUS.zh-CN.md)，下文保留各轮历史状态。

## 2026-10-15 当前状态

组织级配额在 SELF 可见性下的跨成员计数已通过实际 FORCE RLS 验证，测试集群正常回收。M0 浏览器快速 A/B/A、到期及派生清理仍待验收；[M0–M2 最新精确交接](ML_REMAINING_20261015.zh-CN.md)。不得标记整体完成。

## 2026-10-14 21:31续跑：调度公平性与真实周期验证

本次修复retention_supervisor冷却记录占满候选窗口、坏治理策略反复占用批次的问题；新增失败审计/冷却，CLI输出每轮扫描完成计数。10项Python通过/1项PG skip，独立进程后续定时tick另1项通过；Nest数据权限/签名4项、Console lint及隔离Nest build通过。真实PG批次4通过/1失败，失败是既有Office extract子进程50秒超时，不能称整批通过；独立集群已关闭。Next与失败清洗单项复测最终状态见[本次精确证据](ML_CONTINUATION_20261014_2131.zh-CN.md)。

启动核对发现18:24交接落后于18:30–19:31源码：独立调度、ML实验API/UI、proposal/agents、预算账本/租约和runtime/worker已存在，必须先验证现有实现，不能按旧记录重复开发；本次未验收其完整训练业务链。M0仍缺原始共享资产/备份策略与完整派生传播及剩余浏览器权限/团队切换；M1/M2仍未整体通过。没有安装常驻调度服务、生产部署或训练；Office共享实现未改。

## 2026-10-14无权限浏览器补录

普通测试成员member@acme.dev没有数据版本菜单；直接打开带Acme合成run_id的数据页，明确显示“你没有当前组织的数据版本读取权限”，未出现版本/schema/治理内容。该无权限浏览器项已通过；此前本轮记录中的“尚未验收”保留为先前状态。同账号快速切组织仍未验收。



## 2026-10-14真实浏览器与退役清理增量（当前状态）

本轮真实本地浏览器完成300行合成CSV上传、修改清洗方案、确认执行、四种成果生成、选择数据版本、核验schema/profile、发布治理修订1。首次治理保存422定位为前端混入结构schema字段，已改为显式投影治理字段并增加回归。退出Acme登录Globex时，携带Acme来源任务URL仍显示无可见版本；返回Acme后修订1、角色、单位、用途和UTC期限均保留。这是跨账号/团队A/B/A，尚不等于同一账号快速切组织或普通无权限浏览器验收。

新增retention核心：到期后先事务写入退役审计并使关联计划失效，API读取返回410，旧任务结果/成果下载阻断；随后按登记路径、大小和sha256逐文件清理，失败可重试、缺失幂等、未退役兄弟版本保留共享成果。不自动删除原始上传资产或备份，尚未接通周期调度和未来ML job/model生命周期。

当前验证：数据/治理/清洗/退役33项通过（76.21秒）；Nest数据桥接4项通过；真实隔离PostgreSQL2项通过（18.19秒），新增真实worker退役/计划失效/清理及API tombstone验证；lint、Nest build、隔离Next build（27页）与目标Ruff通过。测试数量有重叠，不合并宣称总数。初次PG运行被沙箱拒绝本机连接，获准隔离本机验证后通过。浏览器执行过程中曾短暂Network Error，随后任务完成，此瞬时提示根因尚未确认。

证据：`.test-runs/m0-retention-postgres.log`、`.test-runs/m0-browser-runtime.log`、`.test-runs/m0-governance-browser.jpg`。合成run `0380d03e-de2c-46aa-91e0-105d5ed9d324`，version `afc13e5d-fbcd-4197-aa67-bf962155137a`，治理hash `c4f182fb2df5a884297b48c0b281218c163c89fae2d84e114a6387791eb31e5e`。本地启动改用已安装CLI，修复包管理器启动自动安装问题，并支持.test-runs内独立前端构建目录；保留本地用户与历史报告，未部署生产。

M0仍未正式完成：自动清理调度、共享原始资产/备份策略、完整派生生命周期、同账号快速切团队及无权限浏览器验收需补齐。M1实验API/UI、团队模型真实规划、独立任务池/预算/恢复/test独立job与业务版本预测，M2完整授权包干净复跑/报告/三角色协作仍待完成。以下旧记录保留为历史，不代表当前仍有启动失败。



## 2026-10-14本轮续跑交接

当前源码数据/治理最终独立复测16项通过（128.34秒，exit0），含同日到期读取/下载增量；日志ml-current-governance-final.log。浏览器全链及物理清理仍未通过，M0不标完成。

本地容器真实训练/硬限/无网络与合成进程取消通过；独立PG计划历史RLS、Windows/Linux计算15项、独立Nest/Next构建通过。新库真实浏览器登录和分析页已到达，但上传工具长时间挂起失败，完整链路仍BLOCKED。测试进程树及新PG、专用daemon已关闭，原8080保留。其他同日到期阻断增量保留，M0仍不标完成。下一轮先读[精确交接](ML_CONTINUATION_EVIDENCE_20261014.zh-CN.md)，不要重做或覆盖办公收尾文件。业务预算/租约/真实LLM/test job/预测/客户完整包/报告仍待实现，生产训练关闭。

本轮补录：16项数据/治理回归通过；lint、Nest build、隔离Next production build均通过，27页包含datasets。浏览器已连接，但本地3100最初connection refused；本地demo启动完成v4迁移/保留现有用户与7份终态报告/执行API就绪，Console API在3101的就绪等待超时，真实浏览器链路仍未完成。启动脚本已退出并确认本轮PostgreSQL集群关闭（server stopped）。物理清理/派生传播仍待补齐，M0不标完成。

## 2026-10-14继续收尾：M0仍未正式通过

本批修复治理到期后数据详情和原Office下载入口仍能读文件的缺口。详情先校验治理hash/期限/view用途，过期时不打开机器文件、不返回profile/schema/ref；已配置治理的来源成果下载另核export_raw和期限，未配置治理的旧Office下载保持兼容。新增到期回归并修正UUID包含001导致的隐私断言误判。16项数据/治理聚焦测试通过（50.49秒），lint无警告、Nest构建通过，最终隔离Next构建和本地浏览器流程在继续验证。

到期逻辑阻断不等于物理清理已经完成。原件/共享来源/备份/派生模型的清理传播以及浏览器完整验收仍需补齐，M0不能标completed，不因此开放M1生产训练。

## 2026-10-14注册发布协调检查

本ML对话当前没有正在执行的生产发布。只读代码检查确认执行库已经要求schema_version=4：app/store.py启动拒绝其他版本，app/migrate.py包含data和ml增量迁移，完成后才记录v4。新增表包括wb_dataset_schemas、wb_data_governance_revisions、wb_ml_plans、wb_ml_plan_revisions；本轮记录仅证明隔离测试库迁移，不能假定生产已v4。

注册发布若直接从当前工作区打包Python执行服务，必须审查并同时处理该v4依赖，不能把新启动代码搭配旧v3生产库，也不能绕过启动检查。若注册改动只涉及Console认证，可保持当前已发布执行镜像，待数据域集成另行备份/迁移/验收；避免用旧文件覆盖当前ML/data源码。ML的完整实验API、独立任务池、预算/取消/恢复与M2存档仍未完成，不能随注册开放生产训练。

当前生产版本依据OFFICE_COMPLETION_REPORT.zh-CN.md记录为后端20261014-office1、前端dpl_9ToF2ngEDAsckZWsQtznN8ULpGQM；本次未远程核验，不能视为实时发布探针。不复制或发送Resend等私有凭据。

## 2026-10-14自动化增量交接：仍未完成M0/M1/M2

已补持久schema可核验回填、字段字典/单位/标签/敏感/时点/用途/期限与修订hash，签名治理API、Nest读写权限、Next治理面板；v1行hash/旧清洗manifest不变。执行库增量版本v4，只迁移隔离库，生产未变化。

独立ML计算代码已真实跑通回归/二分类/多分类、4种划分、Dummy+最多3候选、train-only预处理、验证选择/冻结/test/新行预测；14测试通过，600行回归test120行MAE0.023338045577329925。KMeans/PCA/IsolationForest真实内部指标计算通过。计划幂等/修订/确认/治理变化失效核心已持久化，但没有公开实验API/LLM编排。

证据/命令/源码和使用入口见ML_IMPLEMENTATION_REPORT、ML_TEST_REPORT、ML_OPERATION_MANUAL、ML_RUNBOOK的10月14日增量。最终治理API/UI/构建结果需补录，不能沿用新增前的PASS。

下一步必须完成：M0真实浏览器A/B/A/无权限/失效与清洗选择、到期物理清理和派生传播；M1真实团队规划、实验API/UI、独立CPU池/预算/租约fencing/取消回收/恢复、test独立job权限/幂等、业务版本预测；M2原件授权/完整包干净复跑/分析与报告/真实三角色。当前合成证据不是完整授权包。无生产训练、无M3/M4。

日期2026-10-13。本轮第一批代码可本地测试；**M0整体尚未验收完成，不能宣称训练或M0线上可用。**

## 本轮实际实现

1. Python数据版本授权列表/详情、登记产物定位、文件/逻辑/schema核验、稳定row_id、基础profile/适用性原因、旧manifest兼容。
2. 清洗发布manifest补machine_artifact_id、file_sha256、schema/hash；继续四种原有成果。
3. Nest datasets模块/DTO/守卫、datasets:read scope、GET查询绑定签名；Next /datasets页面与分析清洗入口、侧栏。
4. 非破坏性菜单注册脚本；普通角色需明确赋予datasets:read。没有执行生产菜单注册、生产迁移或ML训练。
5. 实施/测试/操作/运维文档已补，入口在README。

## 实际通过证据

- Python数据版本/清洗/bridge/Workbench回归27项通过（新增三类篡改用例前），最终数据版本聚焦9项通过；有重叠，不相加。
- Nest datasets权限与真实本机签名代理2项通过。
- `node scripts/verify-postgres-datasets.mjs`新建随机端口/目录PG集群，迁移与真实应用角色RLS、确认/Worker恢复/原子四产物/版本读取用例1项通过；集群已关闭，无生产凭据输入。
- Ruff、pnpm lint、Nest build、Next build通过；前端scope渲染隔离追加后最终lint通过，独立源码验证目录Next production build通过，27页面含/datasets，无警告。共享.next目录曾EPERM，改用隔离构建，不覆盖办公产物。
- 初始沙箱限制临时目录/loopback，测试在获准本机环境与隔离文件中完成；没有改认证或业务事件循环。

## 生产与共享目录协调

本ML对话未执行生产部署。办公对话通知其日期修复包可能包含部分M0 Python路由/security/workflow/datasets文件，生产datasets:read尚未登记。该消息未由本轮独立线上核验，不作为M0发布证据；生产完整版本/模块/权限/前端必须由集成发布重新核对。

收到协调通知后，本轮不继续修改Workbench.tsx、DataPlanReview.tsx、data/contracts.py、workbook.py、runner.py，不执行生产部署。本轮此前已给Workbench增加一个完成清洗→datasets核对链接；请办公收尾保留该链接或在集成时合并。数据工作流已有manifest扩展，也需和办公日期修复共同保留；不能简单覆盖整个文件回退。

后端datasets签名新增查询绑定规则只针对`GET /api/workbench/datasets`，Nest与Python必须匹配发布。旧Office路由签名保持原合同。清洗可以发布超出ML检查上限的成果，ML详情阻断，不破坏Office功能。

## 未完成与下一批

- 浏览器真实账号全流程及组织A/B/A切换：尚未测试。
- wb_dataset_schemas版本表/旧数据持久回填、用途/留存编辑及删除传播：未实现；当前只有manifest内schema和not_configured留存。
- 完整适用性、标签/预测时点/字段敏感审阅、供训练的类型解析：未完成。
- M1实验合同/规划/确认、baseline/候选、防泄漏划分、冻结独立test、独立训练池/预算/取消/恢复/预测：未实现。
- M2完整原件/脚本/步骤实验包、治理/报告桥接和角色协作，M3 PyTorch与M4广覆盖：未实现。

后续先完成M0剩余合同与浏览器验收，再进入独立ML控制/训练代码。训练不得借用办公Worker或自动在当前服务器启用。

本轮最终复测：调度专项4 passed / 1 PG条件skip（126.62秒）；独立真实PG调度专项1 passed / 4 deselected（51.47秒），覆盖最终SQL公平排序与角色边界，集群已关闭；原清洗PG单项重试1 passed（115.17秒），原批次失败仍保留。最终Console lint、Nest数据桥接4项、隔离Nest build及目标Ruff通过。修复Datasets未定义hasPerm：按experiments:read绑定权限选择器；Next最终结果见精确交接，不能沿用旧27页构建结果。扫描公平性还覆盖默认60秒周期下重试到点与新版本竞争。M0/M1/M2状态保持未整体完成。

最终隔离Next production build通过（exit0，28页，包含datasets与experiments），目录.test-runs/ml-web-build-b56bb40eaab44a51a7b4219112c713d9；日志.test-runs/ml-2131/next-build-final.log。已修复Datasets中未定义hasPerm，保留权限判断，未跳过类型检查。最终lint/Ruff/Nest数据4项/独立Nest build通过。失败历史、PG专项和CLI周期证据均保留；本轮浏览器业务链、真实LLM、业务容器训练、原件完整包复跑为NOT_RUN，不把构建或源码存在当作M0-M2验收。所有本次PG集群已关闭，周期测试子进程已回收，未启动常驻服务或部署生产。


## 2026-10-15正在续跑M0–M2
当前增量、失败证据和待验证项见[10月15日续跑记录](ML_CONTINUATION_20261015.zh-CN.md)。新增代码仍在验证，M0/M1/M2不标整体验收通过，生产训练关闭。旧段落是历史状态。

# 2026-10-15 M0–M2 最新收尾

当前进展与未完成门槛以 [ML_REMAINING_20261015](ML_REMAINING_20261015.zh-CN.md) 为准。最新29项控制回归通过；同账号快速A/B/A和到期浏览器验收仍受独立测试API启动阻塞，不标M0整体完成。

