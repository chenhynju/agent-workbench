# ML实际测试记录

2026-10-26全覆盖复测：提交`2926bff`，CI `40268226788`全部成功；独立离线受限CPU容器ML98通过（含全部41个算法×任务组合）、Torch33通过（含3类可学习样例），主回归164通过/24跳过。已下载并核验逐项指标、模型/checkpoint hash与隔离证据；MLP压力分类效果差如实保留。详见[逐项全覆盖报告](ML_DL_FULL_COVERAGE_TEST_20261026.zh-CN.md)。下文是较早轮次结果。

2026-10-26最新：`cb0f2b9`独立CI传统ML57通过、Torch30通过、主回归164通过/23跳过；本地控制测试39通过、预算前拒绝测试所在账本回归4通过，前端lint及隔离构建通过。命令、日志与剩余门槛见[算法扩展测试记录](ML_ALGORITHM_EXTENSION_20261026.zh-CN.md)。下文保留历史结果。

最新已完成CI：[38795305537](https://github.com/chenhynju/agent-workbench/actions/runs/38795305537)，提交`19ee946`：152 passed/22 skipped，传统ML 15 passed，独立Torch 30 passed/1 warning；三类checkpoint和恢复一致性工件下载后再次核验通过。Windows全量首次运行受沙箱临时目录创建失败阻断，不能称本机全量通过。

最新增量：执行协议字段隔离、必填参数、epoch与checkpoint封套校验及只读Docker调用边界共31项本地通过（4.73秒），全仓Ruff通过。`ca59f89`独立计算CI为主回归136 passed/22 skipped、传统ML 15 passed、Torch 14 passed；新增协议改动的独立计算CI另行记录，不能沿用旧结果。三类实际模型工件、偏弱分类指标及浏览器A/B/A证据见[M3实施状态](ML_M3_IMPLEMENTATION_STATUS.zh-CN.md)。

2026-10-15后续：KMeans及IsolationForest实际归档复跑通过，PCA仍遇本地控制超时；M3隔离CPU容器实际核心14项通过，主回归136通过/22跳过。完整日志与边界见[M3首批实施状态](ML_M3_IMPLEMENTATION_STATUS.zh-CN.md)。

## 2026-10-15 收尾验证

隔离 PG/RLS 2 项、控制回归 8 项、Nest 8 项、实际报告导出与归档 1 项通过；全量 lint、隔离 Nest/Next build、定向 Ruff 通过。[日志、命令与失败边界](ML_REMAINING_20261015.zh-CN.md)。无监督全链路及浏览器剩余场景未通过。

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



## 2026-10-14本轮独立续跑证据

当前源码最终复测：`tests/test_dataset_versions.py tests/test_dataset_governance.py` **16 passed，128.34秒，exit0**。覆盖同日后补的到期文件读取前拒绝/成果下载403与持久治理篡改。日志`.test-runs/ml-current-governance-final.log`。前次会话句柄失效、没有收齐输出，未算PASS；改持久日志后重新执行并确认结果。

本轮6项治理回归20.32秒、真实计划历史PG RLS2项53.15秒、Windows ML15项107.13秒、无网络硬限Linux容器同15项18.36秒通过；合成拟合循环取消后PID实际回收。最终lint和独立Nest/Next构建通过；真实登录与分析页通过，上传工具挂起失败，清洗→数据选择/A/B/A/无权限/失效未通过。保留下方其他同日16项到期增量记录及所有失败，不将重叠用例相加。具体版本、命令、证据和边界见[续跑证据](ML_CONTINUATION_EVIDENCE_20261014.zh-CN.md)。

## 2026-10-14继续收尾验证

- 新到期检查：过期治理在文件读取前阻断数据profile/schema/ref；旧成果下载对已配置治理的来源检查export_raw及期限，未治理Office兼容保留。
- 首轮数据/治理/清洗回归：28 passed、1 failed，100.12秒；失败是旧断言在随机UUID含001时误判泄露，已改检查完整JSON值，不放宽是否返回客户行的约束。
- 修正后数据/治理聚焦：16 passed，50.49秒，含过期不调用_read_artifact且下载403。
- Ruff、pnpm lint（无警告）、Nest build通过。隔离Next构建和本地demo浏览器流程待本批最终记录。没有生产变更；到期物理删除和派生传播仍未完成。

## 2026-10-14增量证据（阶段未完成，未部署）

| 检查 | 实际结果 | 范围 |
| --- | --- | --- |
| 独立锁定ML环境 | 14 passed，43.96秒 | 真实回归/二分类/多分类、4划分、Dummy+3候选、train-only拟合、冻结/单位拒绝、无标签探索 |
| 600行合成回归子进程 | PASS | 4 fits，验证选Ridge，120 test行MAE 0.023338045577329925；真实预测/模型/源码/hash |
| 治理+数据版本第一轮 | 12 passed，41.55秒 | 旧schema核验回填、用途/期限/revision/owner/v1不变 |
| 计划核心+清洗/Office/签名（治理API新增前） | 35 passed，238.20秒 | 幂等/修订/过期/治理改变确认拒绝与旧业务；与12项重叠 |
| 隔离PG治理表/清洗（计划表升级前） | 2 passed，52.12秒 | 非bypass真实角色、跨org/SELF、FORCE RLS、schema UPDATE拒绝 |
| 隔离PG schema v4 | 2 passed，43.78秒 | v4迁移及同治理RLS/清洗；计划表完整业务RLS仍待测 |
| Nest datasets旧签名/权限、lint/Nest build（治理API前） | PASS | 2测试，lint无警告；不能代表新治理UI验收 |
| 增量Python Ruff | PASS | 新ML/治理/API/迁移/测试静态检查 |
| 最终签名治理API与计划核心聚焦 | 5 passed，30.15秒 | read不能write、跨org/owner、重放、revision冲突，持久计划修订/确认 |
| 最终宽回归 | 35 passed、1 failed，796.99秒 | 失败是既有Office extract子进程50秒超时，未削弱超时或认证 |
| Office失败用例单独复测 | 1 passed，22.41秒 | 停重构建、工作区TEMP；证明单用例恢复，不将宽回归失败抹掉 |

命令：`.venv/Scripts/python.exe scripts/verify-ml-core.py --output .test-runs/ml-acceptance-verified-20261014`。办公`.venv`未装sklearn；独立锁为sklearn1.7.2/NumPy2.3.3/SciPy1.16.2/Pydantic2.12.0/joblib1.5.2/threadpoolctl3.6.0。证据`evidence/{results,environment,manifest,plan,split}.json`、predictions.csv、trusted-model.internal.pkl、executed-source。

初次venv ensurepip受TEMP限制，改工作区TEMP。官方源SciPy超时，获准从配置镜像安装精确锁。探索断言曾误匹配not_accuracy说明，改查指标字段后14项通过。socketpair回归获准使用本机隔离目录，未改认证。一次错误测试名test_data_workflow.py及一次Console日志目录错误均未跑测试，不算PASS。最终新增治理API与前端结果按后续验收补录。

独立Next脚本`verify-next-isolated.ps1`不复制.env/生产配置/客户数据，不覆盖共享.next。最初pnpm12复制目录自动安装通过junction改写共享.bin，发现后停止本任务构建并用现有lockfile执行`pnpm install --offline --frozen-lockfile --ignore-scripts --force`恢复链接/启动脚本（840包、无下载，1m44.5s），已核对next.cmd不再含.test-runs。脚本改用已安装Next入口，并前置检查TS依赖，防止自动安装。保留失败日志。

BLOCKED/NOT_RUN：浏览器webview连接超时，真实清洗/治理/选择/A/B/A未验收；硬CPU/RAM/磁盘/无网络/取消回收尚未验收；真实LLM角色、预算/恢复、服务端test隔离、业务预测、完整原件包/干净复跑未实现；双Office本批未测，不能PASS。生产未部署。

日期：2026-10-13。范围：M0第一批数据版本桥接；不是总体ML验收报告。环境Windows、Python3.12.10、Node22.20.0、Next14.2.35；demo合成任务，不调用真实LLM。执行服务、本地SQLite和一次性PG集群分别验证，无生产数据。

## 实际执行结果

| 检查 | 结果 | 证明范围 |
| --- | --- | --- |
| Python新数据桥接+清洗+签名+既有Workbench回归 | 27 passed，81.49秒 | 清洗到新版manifest/接口、Office旧产物、旧数据兼容、文件hash、租户/SELF、签名、取消等 |
| 最终新增schema/行hash/来源确认漂移后聚焦复测 | 9 passed，18.83秒 | 新数据桥接全部用例，包括后补的三种篡改/来源未知情况 |
| 独立本机PG真实角色与v4链路 | 1 passed，28.53秒 | API/Worker角色分离、真实FORCE RLS、方案修订确认、Worker重启、四种成果、版本/manifest/API核验；测试集群已关闭 |
| Nest dataset权限与真实loopback签名代理 | 2 passed | agent:read不继承datasets:read，GET query签名、SELF、未允许参数/POST拒绝 |
| pnpm lint | 通过，无ESLint警告 | Nest类型检查和Next lint；曾有cleanup警告，已修正 |
| Nest build | 通过 | 新datasets模块和DTO注册编译 |
| Next production build | 通过，27个页面含动态/datasets | 新页面和联动链接编译/静态生成；不代表浏览器交互验收 |
| Ruff改动Python与相关测试 | 通过 | 导入/未定义变量等静态检查 |

对应新增用例：golden机器值/类型/hash、不同org和self查询、授权scope、UUID分页/限额、查询签名篡改、legacy与新manifest、等长文件篡改、root越界/产物缺失、v1默认JSON分隔符、重复row_id/Inf、schema/manifest hash变化、清洗确认丢失。profile不返回客户行样例，本地路径不进入响应。

新增代码后所有启用后端路径已分别验证；前端追加scope渲染隔离后，最终lint通过，当前源码在独立验证目录生产构建通过（27页面，含/datasets，无警告）。共享.next目录复建曾EPERM，故使用不含.env/客户数据的源码副本和既有依赖进行隔离构建，未删除或覆盖办公构建产物。27与9有重叠，不相加为36个独立用例；PG与Nest另计。

## 初始失败与处理

受限Windows临时目录导致pytest fixture创建失败，改为新建工作区内测试目录。沙箱阻止asyncio loopback socketpair，TestClient初始化挂起；获准在本机测试环境执行后恢复。Nest本机HTTP同样需该环境。未修改业务事件循环或绕过认证。

文件篡改测试最初用text写入，Windows换行转换引发size mismatch；改用等长bytes篡改，明确验证sha拒绝。PG工具接口最初引用不存在的getBinaryPath，修正为项目已有native.pg_ctl后迁移/测试通过。

## 未测试/未交付

- 浏览器真实账号登录→组织→版本选择→切换A/B/A→清洗入口完整交互：NOT_RUN。
- 本批生产部署/版本一致性及线上验证：NOT_RUN。
- 数据用途/留存编辑、到期/删除与完整原件存档：未实现，不能填pass。
- 独立schema表迁移/回填：未实现；本批只有manifest内schema。
- ML训练池、ExperimentPlan、baseline/候选/独立test、预算/取消容器、预测与实验包：未实现。
- 算法广覆盖、PyTorch、RAG/MCP、多角色数据实验协作：未实现。
- WPS/Microsoft及往返：本批未重测，保留awaiting_compatibility。

不宣称M0正式通过，也不将build/API成功当总体业务交付完成。后续按[平台测试规格](DATA_AI_PLATFORM_TEST_PLAN.zh-CN.md)及原ML用例补证据。

本轮最终复测：调度专项4 passed / 1 PG条件skip（126.62秒）；独立真实PG调度专项1 passed / 4 deselected（51.47秒），覆盖最终SQL公平排序与角色边界，集群已关闭；原清洗PG单项重试1 passed（115.17秒），原批次失败仍保留。最终Console lint、Nest数据桥接4项、隔离Nest build及目标Ruff通过。修复Datasets未定义hasPerm：按experiments:read绑定权限选择器；Next最终结果见精确交接，不能沿用旧27页构建结果。扫描公平性还覆盖默认60秒周期下重试到点与新版本竞争。M0/M1/M2状态保持未整体完成。

最终隔离Next production build通过（exit0，28页，包含datasets与experiments），目录.test-runs/ml-web-build-b56bb40eaab44a51a7b4219112c713d9；日志.test-runs/ml-2131/next-build-final.log。已修复Datasets中未定义hasPerm，保留权限判断，未跳过类型检查。最终lint/Ruff/Nest数据4项/独立Nest build通过。失败历史、PG专项和CLI周期证据均保留；本轮浏览器业务链、真实LLM、业务容器训练、原件完整包复跑为NOT_RUN，不把构建或源码存在当作M0-M2验收。所有本次PG集群已关闭，周期测试子进程已回收，未启动常驻服务或部署生产。


## 2026-10-15正在续跑M0–M2
当前增量、失败证据和待验证项见[10月15日续跑记录](ML_CONTINUATION_20261015.zh-CN.md)。新增代码仍在验证，M0/M1/M2不标整体验收通过，生产训练关闭。旧段落是历史状态。

# 2026-10-15 最新证据

见 [遗留收尾证据](ML_REMAINING_20261015.zh-CN.md)。报告、完整规划、独立训练/test、实际取消/崩溃恢复和29项控制回归通过；PG断言与清理异常分开记录，浏览器栈未就绪、Office兼容未验收，不能记整体PASS。

