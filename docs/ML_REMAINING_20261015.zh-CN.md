# M0–M2 遗留收尾：2026-10-15 当前证据

后续增量：KMeans/IsolationForest完整授权包原件复跑及同账号快速A/B/A已通过；PCA执行控制超时、浏览器到期保存、Office视觉兼容等仍未闭合。M3已启动独立CPU MLP核心，最终已完成CI为38751396729。精确结果、失败及后续代码验证见[最新实施状态](ML_M3_IMPLEMENTATION_STATUS.zh-CN.md)，本文件下文为此前证据。

这是增量开发交接，不是整体完成或生产启用声明。本轮没有修改生产数据库、权限、密码或训练配置。此前 `/agents` 前端发布和源码归档不代表 ML 已部署。

## 本轮已闭合

1. 报告关联不再依赖模型复制 UUID。服务端绑定实际任务证据，ReportWriter 只生成解释及局限，Reviewer 独立核对；拒绝“接受但仍有未解决问题”的评审。
2. 真实报告闭环通过：`.test-runs/ml-reportwriter-historical-20261015.log`，1 passed，17.76 秒。真实 ReportWriter/Reviewer 调用并记账，实际生成 xlsx/docx/pptx/Markdown。使用历史合成库副本，只有治理解释时点固定在原有效期内；签名、租约、预算仍使用真实时钟，原证据未覆盖。Office/WPS 兼容及视觉验收仍 BLOCKED。
3. 真实 Planner/Reviewer 完整方案、修订和 hash 确认通过：`.test-runs/ml-complete-plan-governed-20261015.log`，1 passed，47.31 秒。首次失败为验收目标与治理标签定义冲突；保留 `.test-runs/ml-complete-plan-20261015.log`。模型方案与治理不符时，现保留方案和必要追问，标记 needs_input，不允许确认训练。
4. 上述真实方案接实际独立 CPU 训练和独立 test 通过：`.test-runs/ml-team-execution-20261015.log`，1 passed，490.96 秒；`.test-runs/ml-real-team-execution.json` 保存方案、确认 hash 和实际结果。没有重发付费规划调用，也没有修改治理时钟。
5. 真实训练取消及控制进程崩溃恢复通过：`.test-runs/ml-real-recovery-fixed-20261015.log`，2 passed，190.81 秒。只杀测试启动的独立控制子进程；取消证明容器消失和结算，崩溃证明回收、fencing、旧执行者不能发布、不自动重拟合。为避免等待两分钟，只提前该测试任务的租约截止时间，未更改签名验证。
6. 最新预算、治理及留存回归：`.test-runs/ml-control-final-20261015.log`，29 passed、2 skipped，216.74 秒。PG 用例独立运行；跳过不记通过。
7. 新增无监督复跑比较：完整模型字节 hash、行 ID、全部标签/投影/异常分数及内部指标必须匹配；比较失配即失败。`.test-runs/ml-report-replay-final-20261015.log` 三项控制测试通过；真正三算法容器链路另记录，不以控制测试替代。
8. HTTP 已知拒绝响应在释放响应流失败时，不再误记为“结果不确定”；仅保存 HTTP 状态，不泄漏上游错误正文。Nest 回归 `.test-runs/ml-cleanup-nest-20261015.log`：8/8 通过。全量 `pnpm lint`：`.test-runs/ml-cleanup-lint-20261015.log`，Nest 类型检查和 Next lint 均通过。最新隔离 Nest build 通过：`.test-runs/ml-api-build-4a15ddf930164330a2d57b2c45cf95ba/build.log`。
9. SELF 可见性下的组织预算计数改为事务内组织聚合，随后恢复 SELF，不返回其他成员记录。真实隔离 PostgreSQL FORCE RLS 与双成员配额测试 `.test-runs/ml-cleanup-quota-pg-20261015.log`：2 passed，15.45 秒，测试集群正常停止。没有修改生产角色或策略。
10. 控制器放弃不确定执行后立即结束租约，并在同次 tick 恢复和 fencing；已知容器回收前不释放保留额度，不自动重新拟合。`.test-runs/ml-cleanup-worker-retry-20261015.log`：8 passed，21.14 秒，含已注册/未取得容器 ID 两种异常状态、预算/幂等和报告/复跑控制检查。这是状态测试，池替身不作为实际训练证据。
11. 报告执行源码和实际依赖快照随四种附件入包；附件大小、hash、完整四件套均校验，缺件拒绝归档。`.test-runs/ml-cleanup-report-archive-final-20261015.log`：1 passed，21.26 秒，含真实固定 Office 工具导出、完整包集成及缺件拒绝；使用完整历史合成证据副本，保留原父任务关联，仅治理与数据版本解释时点回到有效期内，签名/预算/租约时钟不变。复用此前真实评审结果，没有新增 LLM 调用，也不冒称本次重新训练。
12. 最新独立 Next production build 通过：`.test-runs/ml-cleanup-web-build-retry-20261015.log`，构建目录 `.test-runs/ml-web-build-cbdda7a67cb04a9cbe37c2c7dd3afb55`。没有共用或覆盖开发 `.next`。定向 Ruff 和 git diff --check 通过。第一次受 Windows 执行策略/临时目录限制的原始失败日志保留，重试使用批准的隔离本地测试方式。

## 环境与失败边界

- 旧专用本地池镜像缓存缺失，恢复失败；从原离线锁定源码/依赖重新构建并执行 clean/train/test/predict 四个真实入口资格检查。新镜像 `sha256:bb18c81d29f45ff8120f7974d5bbe3749b7cb2039e9ac8f7fbd20fea8329c8d8`；保留旧 pool-config-historical.json。不同镜像不可冒称同一锁定环境。
- 旧隔离 PG 关闭异常日志 `.test-runs/ml-postgres-final-20261015.log` 保留；清理脚本已增加仅针对自己集群的有界停止和状态检查，最新两项测试及停止均通过，见上。
- 无监督完整链路 `.test-runs/ml-exploration-vertical-20261015.log`：3 failed，1564.28 秒。KMeans 创建容器结果不确定；PCA、IsolationForest 已实际探索及归档，但复跑阶段遇创建/回收 RPC 超时。尚无三算法全链路通过证据；不得以已有核心计算通过替代。新的控制器修复覆盖任务及时进入恢复状态，容器环境稳定性仍需实测。
- 既有真实崩溃恢复测试在 Windows 使用 child.kill；虚拟环境启动器可能还有后代进程，因此进程树彻底终止证据需补强。旧两项 PASS 不升级为所有 Windows 控制器崩溃场景验收。
- 浏览器 fixture：`.test-runs/ml-browser-b569c2ce-9a03-4b62-aba2-8f5f6a8ca51f`。新临时组织 A/B、无权限账号及合成失效数据创建成功，但控制台 API 在 300 秒内未就绪；两次浏览器访问 3100 连接拒绝，未完成业务验收。只关闭该测试子进程树，第一次 PG fast stop 超时；再检查已无该测试 postmaster.pid。不得用旧截图替代本轮证据。

## 剩余门槛

- M0：同账号快速 A/B/A、浏览器到期失效和派生清理；常驻清理服务部署/告警验收；外部备份及客户下载副本的删除责任。
- M1：分类和其他划分已有真实核心计算证据，完整 API/浏览器分类及时间/实体场景尚需收齐；生产资源池运维与资格检查仍缺，生产训练禁用。
- M2：三算法完整 API/归档/原件复跑仍失败待修复；报告附件与执行记录入包已验证，但报告在全新锁定环境复跑、跨环境可交付复现、MS Office/WPS 视觉兼容及可见三角色浏览器交接仍未验收。
- 跨模块：最新 Nest/Next lint 与隔离构建均通过；不能把单项构建或 API 200 作为整体业务通过。生产训练继续禁用，本轮没有生产 ML 发布。

## 命令与继续入口

实际测试脚本分别为 `tests/test_ml_live_agents.py`、`test_ml_team_execution.py`、`test_ml_runtime_recovery.py`、`test_ml_exploration_vertical.py`。真实调用由显式 `ML_REAL_TEAM=1` 开启；实际池测试使用 `ML_LOCAL_POOL_CONFIG`，从 `.test-runs/ml-runtime-replay-20261015/pool-config.json` 获取当前合格本地池，不读取平台密钥进入容器。

浏览器栈使用 `scripts/start-ml-browser-test.mjs` 和隔离 web/api build 目录，独立新库，不使用 `fullstack.mjs` 的共享数据库或 seed。运行 `scripts/ml-checkpoint.py` 读取当前证据摘要。归档、测试日志、原始失败与未完成源码保留在本地；接续时先检查池的有界生命周期及测试是否已结束，避免并发控制不同数据库的同一 Docker 池。
