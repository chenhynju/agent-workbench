# 2026-10-14续跑证据与精确交接

M0/M1/M2仍未整体完成。保留其他同日收尾记录；本节只描述本次直接执行的验证及其边界。未生产部署、未改生产schema/权限/密码、未运行seed、未git init，未修改Workbench.tsx、DataPlanReview.tsx、data/contracts.py、workbook.py、runner.py。

## 实际代码增量

- 持久schema/治理payload/hash/期限一致性防篡改；完整嵌套ExperimentPlan在划分、选择、冻结、评估、预测前重新校验，拒绝审阅后非法预算或候选参数变更。
- 计划与修订历史的复合父关系及真实PG FORCE RLS验收。v4只迁移新测试库。
- 独立本地容器验收工具链：专用临时Docker daemon/socket/data-root/exec-root，不接默认docker.sock，不修改默认daemon、桥接、防火墙或既有服务。Docker Hub超时后用WSL系统Python与16个项目精确锁定Linux wheels离线组装rootfs，逐文件hash，再打成确定性归档构建不可变镜像。
- 训练容器UID65534、无网络、无平台密钥或客户挂载、只读根、capabilities空、seccomp/no-new-privileges，1CPU/1GB/64进程，/tmp与/output各64MB tmpfs，有限CPU/墙钟。真实计算后验证合成训练循环强制取消及进程回收。**不等于业务预算/租约fencing/恢复/独立test job已完成。**
- 独立Nest源码构建和浏览器fixture栈，避免借用共享dist/.next、根.env、8080服务或既有数据库。新PG只插入最小测试账户，不运行seed；真实HttpOnly登录/RBAC/签名保留。后来为工具挂起增加30分钟自动回收及service-pids记录，此小生命周期补丁只做语法检查。

## 实际验证

| 检查 | 结果 | 证明边界 |
| --- | --- | --- |
| 持久治理/签名API/计划核心 | 6 passed，20.32秒 | schema与用途payload篡改、owner/org/scope/nonce/revision/计划失效；晚于此测试的到期增量另复测 |
| 当前源码最终数据/治理回归 | 16 passed，128.34秒，exit0 | 独立复测同日后补的到期读取前拒绝/下载403，日志ml-current-governance-final.log；与6项重叠，不相加 |
| 新计划历史真实PG RLS | 2 passed，53.15秒 | v4迁移、四张新增表FORCE RLS、跨org/SELF/父关系、schema UPDATE拒绝及真实清洗链；随机新集群正常关闭 |
| 独立Windows锁定ML环境 | 15 passed，107.13秒 | 新增嵌套计划执行前重校验；真实回归/二分类/多分类、四划分、train-only拟合、冻结/预测/探索 |
| 独立Linux容器 | 15 passed，18.36秒 | 同计算用例，实际检查网络/只读/非root/密钥环境/cgroup/tmpfs；与Windows相同用例，不合并宣称30项 |
| Linux合成回归 | PASS | 600行、4 fits、验证选linear/Ridge、test120行MAE0.02333804557732489、RMSE0.02612589088900989 |
| 本地合成容器取消 | PASS | exit137、Running=false、Pid0、原宿主PID消失、无剩余容器，专用daemon关闭；不是业务取消/账本证明 |
| 最终pnpm lint | PASS | API tsc和Next lint，无警告 |
| Nest权限/签名与build | PASS | 前轮最终3项真实loopback/守卫；本轮另做独立Nest源码构建通过 |
| 独立Next production build | PASS | 27页含datasets，无警告；构建快照不等于后续办公改动都已兼容 |
| 真实浏览器登录/分析页 | PASS | 新库合成owner登录，显示组织A、A/B选项及清洗方案入口 |
| 浏览器上传及完整业务链 | BLOCKED/NOT_RUN | fileChooser.setFiles长时间挂起后backend node不可用；未完成上传/清洗/治理/选择、无权限/失效/A/B/A |

后续同日源码还补了到期后profile/schema/ref读取和旧成果下载检查，原记录16项通过50.49秒。本轮阅读其代码与交接后独立复测当前源码，16项通过128.34秒。首个复测会话句柄失效，未知输出未算PASS；改持久日志重新执行并收齐exit0。物理清理和派生传播仍未实现。

## 证据位置

- Windows：`.test-runs/ml-revalidation-20261014/evidence`，含实际plan/split/指标/预测/内部模型/源码/环境/锁与hash。
- Linux：`.test-runs/ml-sandbox-372df0d84c464d48b3f21bd4a66e4c18`，含qualification.json、run.log、rootfs-manifest.json、rootfs-archive.json、image-id.txt、container-inspect.json、cancel.log、evidence.tar.gz和extracted/evidence。
- 镜像：`sha256:5df3bd10fba7604a5dbfc908fac5f873a398f176619a0a7d396907d58f1f110e`；系统Python3.12.3/glibc2.39，sklearn1.7.2/NumPy2.3.3/SciPy1.16.2与计算锁一致。
- cgroup实际读取cpu.max=100000 100000、memory.max=1073741824、pids.max=64；/output容量67108864；只有lo，真实TCP外连失败。IPC=none令joblib提示无semaphore并进入serial，真实fit/指标完成。
- 通用compute results中resource_isolation仍为NOT_VERIFIED，没有伪造覆盖；本地容器限制以外层qualification、run.log和实际inspect/probe为准。客户原件复跑raw_replay=NOT_IMPLEMENTED、production_enabled=false。
- Nest：`.test-runs/ml-api-build-2d6daf32104f4925857356fb1907f843/build.log`；Next：`.test-runs/ml-web-build-0a82b7cd4d54437683043784fcf401e3/build.log`。
- 浏览器：`.test-runs/ml-browser-264b5014-7352-4ff0-8fdf-39091f08c3b1/browser-evidence.json`及服务日志/raw-synthetic.csv。上传未成功，不把fixture文件存在算上传通过；没有截图或完整链路证据。

## 复现入口与已保留失败

计算：`.venv/Scripts/python.exe scripts/verify-ml-core.py --output <新的.test-runs目录>`。真实PG：`node scripts/verify-postgres-datasets.mjs`。独立构建分别执行`powershell -NoProfile -ExecutionPolicy Bypass -File scripts/verify-next-isolated.ps1`和`verify-api-isolated.ps1`。

浏览器：在交互终端用`node scripts/start-ml-browser-test.mjs <绝对web构建目录> <绝对api构建目录>`。脚本需要空闲3100/3101，执行服务/PG随机端口，30分钟自动回收；输入stop或Ctrl+C停止。工具stdin可能已关闭，此时根据service-pids及精确测试PG目录回收，仅处理本任务进程树。测试账号owner@ml-browser.test/guest@ml-browser.test和脚本内密码仅用于新fixture库，不得用于真实用户。

容器：prepare-ml-sandbox.py白名单复制；pip download按requirements-ml-test.lock下载cp312/manylinux_2_27、manylinux_2_28、manylinux2014 wheels；WSL以隔离系统解释器运行prepare-ml-rootfs.py；Windows运行pack-ml-rootfs.py；WSL运行verify-ml-sandbox.sh。没有向Office环境或现有WSL Python安装训练依赖。

保留失败：Docker Hub TLS timeout；直接NTFS多文件构建600秒超时；rootfs vendor共享库解析后修正；首次独立Nest引用不存在的tsconfig.build.json后按实际文件修正；迁移自带菜单导致fixture重复ID后改skipDuplicates；8080占用改随机执行端口；首次Nest健康启动超时后改独立构建与有限启动期限。均不是PASS。

浏览器上传挂起后，精确匹配本任务启动器及独立api构建路径，终止该进程树；pg_ctl对该新测试目录fast shutdown成功。未停止原8080服务。容器验收后daemon日志确认shutdown。失败尝试可能仍有专用Linux临时构建缓存；应按日志具体路径核实，不批量清理未知/tmp目录。工作区代码与证据保留。

## 下一步与部署门槛

M0：完整适用准入、留存物理删除与派生/备份传播、浏览器全链。M1：真实团队LLM规划/必要追问及可见交接，公开实验API/UI；业务训练任务/预算预占结算/幂等租约fencing/恢复/取消，独立test job权限与幂等，新版本业务批量预测。M2：原件授权完整包、干净锁定环境从原件清洗复跑，接现有分析和Excel/Word/PPT，真实Planner/Reviewer/ReportWriter。固定工具不是Agent；合成源码/模型证据不是客户完整授权包。

不得将本地容器验收当生产池资格。生产执行库v4依赖尚未由本轮迁移或核验；权限未登记、无发布，生产训练关闭。双Office本批缺真实兼容验证，BLOCKED；保留旧宽回归35通过1超时和单项复测记录，不抹掉失败。M3/M4未开展。
