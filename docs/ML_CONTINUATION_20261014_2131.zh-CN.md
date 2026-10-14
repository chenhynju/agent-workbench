# ML 21:31续跑证据（2026-10-14）

本次未完成M0/M1/M2整体验收，未生产部署、未改生产schema/权限/凭据、未训练、未使用Office Worker训练。当前目录没有.git，不执行git init。未修改Office共享Workbench.tsx、DataPlanReview.tsx、data/contracts.py、workbook.py、runner.py。

## 真实启动状态

启动读取README、ML实施/需求/设计/测试/操作/运维交接及最新办公完成报告。18:24文档落后于18:30–19:31源码：已存在retention_supervisor、ML proposal/agents/API/UI、作业/CPU账本/租约、独立runtime/worker/entrypoint。保留这些已有增量，不宣称它们已整体验收，也不重新实现。CIM进程查询被拒，未发送跨聊天消息；所涉及源码修改时间未继续变化。无法由进程查询确认其他聊天任务状态。

## 本次实现

- retention_supervisor在SQL筛选阶段排除冷却版本，替代先LIMIT(batch*5)再在Python跳过。修复前排等待重试版本遮挡后续可处理版本。
- 治理校验等失败记录dataset_retention_attempt审计并参加冷却，避免坏策略每轮霸占批次。事务外清理、登记路径/大小/hash、共享成果保护及原件/备份保留边界沿用现有核心。
- SQLite使用julianday、PostgreSQL使用timestamptz epoch判断冷却，保留时区语义。
- CLI每轮打印retention_scan_completed/processed，可区分空闲扫描和未启动。--local-development及拒绝production门槛保留；没有安装系统定时服务。
- 新tests/test_retention_scheduler.py覆盖6个冷却版本之后第7个可处理、失败审计/冷却/到期重试、真实PG worker/API角色边界、真实独立进程后续定时tick。
- verify-postgres-datasets默认纳入调度测试；--data-only只复测原有清洗PG失败，避免重复通过的ML检查。

## 已收齐结果

- .test-runs/ml-2131/python-approved.log：10 passed / 1 skipped，105.47秒；retention scheduler + retention核心 + ML jobs，skip为单独PG用例，不计通过。
- .test-runs/ml-2131/cli.log：1 passed，38.60秒；独立凭据剥离子进程先扫描未过期策略，再在后续10秒tick真实退役/清理，finally回收该进程。测试用合成策略推进时间并重算hash，不是客户策略更新接口验收。
- .test-runs/ml-2131/postgres-approved.log：4 passed / 1 failed，215.76秒；真实随机PG库v4迁移、FORCE RLS治理及调度worker边界通过，但既有test_data_postgres在Office extract子进程50秒超时，整批FAIL。集群finally server stopped，不把4项相加到Python总数。
- Ruff目标源码和新增测试通过。后续构建/复测结果见本文件追加。

## 已保留的环境失败

首次沙箱Python TestClient长期无输出，已中断该会话；未记PASS。首次PG loopback EACCES，finally关闭专用集群；不算产品验收。首次隔离Next/Nest构建在创建node_modules junction处Access denied，已申请仅本地隔离构建复测。不修改业务认证、资源限制或Office超时值来制造通过。

## 当前剩余门槛与下一步

M0仍需共享原始资产/备份明确策略及物理处理、ML模型/预测/归档完整派生传播、同账号快速切团队及失效浏览器验收。周期程序在本地有真实进程证据，不等于部署了常驻服务；尚无重启服务/多实例运维验收。

M1现有源码需先验证而非按旧文档重造：团队真实LLM/必要追问与可见角色、实验页面/签名API→冻结计划→受限容器训练→独立test job→业务新版本预测纵向闭环，预算/租约/取消/恢复及权限全链。jobs单元和PG治理传播通过不等于实际容器业务链通过。M2探索核心之外，客户原件授权完整包/干净锁定环境从原件复跑/Excel Word PPT报告/真实三角色仍未验收。没有本次真实LLM、浏览器、容器训练或完整包新证据。生产训练保持关闭。

先复核清洗PG超时及最新Office共享状态，再续M0浏览器/派生门槛；复用现有M1代码。证据目录保留，不清理未知进程/数据库/缓存。

## 后续收齐及最终源码变更

原清洗PG失败只复测该用例：node scripts/verify-postgres-datasets.mjs --data-only，1 passed / 115.17秒，finally server stopped；日志postgres-data-retry.log。保留原批次失败，不覆盖为全绿。

完整Next诊断暴露数据版本页已有实验链接引用未定义hasPerm，已增加useAuthStore的experiments:read权限选择器。未改Office页面。verify-next-isolated.ps1现先捕获完整stderr，再按exit code判定；旧脚本在PowerShell首条stderr即中断诊断。最终重建/再lint仍需收齐结果。

调度进一步按最久未尝试优先排序，避免默认interval=60/retry=60时坏策略每次冷却刚结束又占满批次。新SQLite及PG断言覆盖“已就绪重试让位给未尝试版本”。最终SQL版本需以scheduler-final.log及postgres-retention-final.log为准，前轮通过不能代替最终源码验证。

retention.remaining文案已从future_ml_jobs更新为实际尚未闭合的模型/预测/归档生命周期；计划失效和现有作业取消请求沿用原有代码，不把文案更新当成新增派生清理实现。

最终调度源码验收：scheduler-final.log为4 passed / 1 skipped / 126.62秒（最终SQL及真实CLI），postgres-retention-final.log为1 passed / 4 deselected / 51.47秒（真实PG最终SQL/角色/公平排序），专用集群server stopped。最终Console lint无警告，Ruff通过，node --check通过。数据桥接Nest4项和隔离Nest构建已通过。Next最终重建独立于共享.next，结果待后续本节收齐。

新选项：node scripts/verify-postgres-datasets.mjs --retention-only只跑真实PG调度专项，--data-only只跑原清洗链；默认仍跑完整所列检查，不以专项替代全量。

两次自动审批审查超时均未执行请求，按工具提示各重试一次后获准本地验证。不是产品测试失败，不据此放宽业务权限或改生产。

最终隔离Next production build通过（exit0，28页，包含datasets与experiments），目录.test-runs/ml-web-build-b56bb40eaab44a51a7b4219112c713d9；日志.test-runs/ml-2131/next-build-final.log。已修复Datasets中未定义hasPerm，保留权限判断，未跳过类型检查。最终lint/Ruff/Nest数据4项/独立Nest build通过。失败历史、PG专项和CLI周期证据均保留；本轮浏览器业务链、真实LLM、业务容器训练、原件完整包复跑为NOT_RUN，不把构建或源码存在当作M0-M2验收。所有本次PG集群已关闭，周期测试子进程已回收，未启动常驻服务或部署生产。

本轮结束记录：2026-10-14T22:57:10.2122312+08:00
