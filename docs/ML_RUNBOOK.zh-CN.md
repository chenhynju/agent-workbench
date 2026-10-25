# ML开发与运维记录

2026-10-26：新白名单要求`source_hashes`与控制面contracts/train/explore/registry/entrypoint精确匹配，失败码`algorithm_registry_requires_requalified_cpu_image`。应重建并重新验证隔离镜像；禁止删校验、伪造资格或借Office Worker fit。生产训练仍禁用。新增资源上限/命令和未验证项见[扩展验证记录](ML_ALGORITHM_EXTENSION_20261026.zh-CN.md)。

执行协议增量：`validate_execution_packet`在不导入Torch的控制层按train/resume/test/predict校验精确字段及checkpoint封套，拒绝混入holdout和孤立checksum；它不承担认证或checkpoint可信归属。回归命令为`.venv/Scripts/python.exe -m pytest -q tests/test_torch_contracts.py tests/test_ml_runtime_inventory.py`。公开调度接入仍须验证父任务、组织、fencing与原子持久化，当前生产训练禁用。

M3运维边界：CPU依赖使用独立hash锁与计算镜像，Office不安装torch；本机镜像构建超时不标资格通过，当前真实训练证据来自受限离线CI容器。代码、镜像与恢复范围见[M3首批实施状态](ML_M3_IMPLEMENTATION_STATUS.zh-CN.md)。

## 2026-10-15 收尾交接

不确定容器结果须回收与 fencing，保留预算占用；不得以重新派发训练掩盖未知结果。隔离 PG 清理增加仅限自有集群的停止检查。[最新测试、日志和未完成门槛](ML_REMAINING_20261015.zh-CN.md)。浏览器和生产资源池尚未验收。

## 2026-10-14 21:31续跑：调度公平性与真实周期验证

本次修复retention_supervisor冷却记录占满候选窗口、坏治理策略反复占用批次的问题；新增失败审计/冷却，CLI输出每轮扫描完成计数。10项Python通过/1项PG skip，独立进程后续定时tick另1项通过；Nest数据权限/签名4项、Console lint及隔离Nest build通过。真实PG批次4通过/1失败，失败是既有Office extract子进程50秒超时，不能称整批通过；独立集群已关闭。Next与失败清洗单项复测最终状态见[本次精确证据](ML_CONTINUATION_20261014_2131.zh-CN.md)。

启动核对发现18:24交接落后于18:30–19:31源码：独立调度、ML实验API/UI、proposal/agents、预算账本/租约和runtime/worker已存在，必须先验证现有实现，不能按旧记录重复开发；本次未验收其完整训练业务链。M0仍缺原始共享资产/备份策略与完整派生传播及剩余浏览器权限/团队切换；M1/M2仍未整体通过。没有安装常驻调度服务、生产部署或训练；Office共享实现未改。

## 2026-10-14本地浏览器与隔离构建

本地fullstack启动已改为执行已安装的CLI，避免启动时包管理器重新安装依赖。启动前先生成Prisma客户端；若曾因依赖恢复而出现类型缺失，须完成生成后重新lint。可通过WORKBENCH_TEST_WEB_DIR指定工作区.test-runs内部已构建的独立Next目录，避免覆盖Office共享.next；其他目录会被拒绝。使用demo模式仅验证合成流程，不能代替真实团队模型规划验收。

retire_expired先提交逻辑退役和计划失效，cleanup_retired后执行登记成果清理，两者不可合并成包含文件IO的长事务。原始资产、共享引用、备份和未来ML任务生命周期尚未接通，当前不得宣称自动到期彻底清除。真实隔离PG验证命令node scripts/verify-postgres-datasets.mjs已覆盖worker退役/计划失效/清理/API410，2项通过，测试集群已关闭。未使用生产库或生产凭据。

## 2026-10-14续跑本地验收与阻断

专用临时Docker daemon/不可变离线镜像实际通过合成容器隔离和训练验收，并完成合成进程KILL回收；daemon日志确认shutdown。新PG fixture浏览器栈真实登录/分析页可达，上传工具挂起失败后按精确进程树和测试PG目录回收；原8080及办公库未动。独立构建/镜像/资源/日志/失败和剩余缓存位置处理见[续跑runbook](ML_CONTINUATION_EVIDENCE_20261014.zh-CN.md)。业务资源池预算/fencing/恢复、独立test job、原件复跑/真实角色/报告及M0物理清理仍未完成，不开放生产训练。

## 2026-10-14开发增量与发布阻断

执行库升级到v4；新增治理/schema/计划历史表、父约束与FORCE RLS。生产仍未迁移；不要单独发布要求v4的API到v3库。本轮只用`node scripts/verify-postgres-datasets.mjs`新建随机端口/目录测试集群，结束关闭；不读生产凭据。

依赖仅安装工作区`.ml-venv`，锁见requirements-ml.lock；Windows TEMP用`.test-runs/ml-temp`。真实ML测试通过独立剔除平台密钥的子进程，BLAS线程1；不代表OS级无网络/硬资源隔离。Windows未找到Docker命令，获准WSL枚举发现Ubuntu-24.04，Docker daemon可用性另行验证；不为了训练自动修改WSL/生产服务。

治理写权限新增datasets:manage；非破坏性注册脚本同时登记menu_datasets/btn_datasets_manage，仅关联OWNER，普通角色需明确配置。本轮未运行注册脚本。新ML计划控制核心未接完整适用检查/队列/预算/租约，不能把确认状态当训练准入或已训练。计算验收依赖全锁在requirements-ml-test.lock（引用requirements-ml.lock），与办公环境分离。

Next构建用`./scripts/verify-next-isolated.ps1`复制白名单源码到独立目录，保留日志；无.env/生产配置/客户数据，不覆盖共享.next。若失败修源码后用新目录重建，不清理办公目录。最初pnpm12通过依赖junction改写共享.bin，已停本任务构建，按现有lock离线强制重建依赖（忽略安装脚本、无下载），核验启动脚本无测试路径。脚本现直接调用已安装Next、先检查TS依赖，禁止为构建自动安装。业务源码/lockfile未因依赖修复修改。

WSL Ubuntu-24.04只读检查发现docker CLI，但`docker info`因`/var/run/docker.sock`不存在失败，daemon未运行；同时存在systemd用户会话启动错误。没有启动/修改该daemon、WSL配置或生产服务。当前CPU池准入仍BLOCKED。

生产准入必须补：独立CPU池网络/挂载/密钥/资源硬限与实际取消，预算预占结算/租约fencing/恢复，独立test分片/权限/幂等，浏览器全链、真实LLM角色、原件授权完整包及干净复跑、备份恢复和审核发布。当前不开生产训练。留存只能拒绝新用途，不能声称已物理删除源件/模型/备份/外部副本。

日期：2026-10-13；本批仅M0桥接第一批，训练池与M1接口不存在，未进行生产发布。

## 本批变更与准入

Python增加读取路由，既有清洗manifest增加schema与产物引用；没有新ML执行队列，也没有新PG表。本批沿用现有数据版本/计划/产物RLS，不声称已交付设计中的schema版本表。

先发布相容的执行API与Nest，再前端。执行服务缺少datasets路由时前端会报错，不回退到任意宿主文件读取。权限菜单按增量脚本登记；普通角色赋权需精确审阅。生产发布仍需当时部署授权/环境核对，不能直接运行本机脚本。

数据GET查询先在短事务中收集授权metadata，文件读取和hash/profile核对在事务外；不执行LLM或fit。单文件20MB、10万行、100列、200万单元格是检查上限，不是训练profile承诺。来源清洗可继续发布更宽表；ML读取拒绝超限，不因此破坏Office成果。

## 验证命令

Python在项目根执行：`.venv/Scripts/python.exe -m pytest tests/test_dataset_versions.py tests/test_data_pipeline.py tests/test_bridge.py tests/test_workbench.py -q`。受限Windows若socketpair初始化挂起，应使用获准本机网络的测试环境，不改业务asyncio；临时目录权限问题则指定工作区新建的`--basetemp`目录。

在console执行`pnpm lint`、`pnpm --filter @llm-console/api run test:datasets`、`pnpm --filter @llm-console/api run build`、`pnpm --filter @llm-console/web run build`。

独立真实PG验收：项目根`node scripts/verify-postgres-datasets.mjs`。仅Windows，本机已有embedded-postgres依赖；脚本新建随机目录/端口和一次性凭据，建立`dataset_validation_test`库、迁移、运行测试、finally关闭本次集群，不读取项目/生产凭据。验证目录位于忽略的data下；保留日志供排障，不自动递归删除。需要本机loopback与启动进程权限。

## 故障与回退

hash/大小/schema不一致阻断使用，排查文件和元数据来源，不能覆盖旧数据或伪造hash。来源任务/资产权限变化要重新读取，不使用浏览器旧详情授权。训练能力永远false，直到后续独立池和M1验收通过。

回退本批前端/Nest时可保留manifest新增字段，旧Office代码忽略它们；不能回滚数据库覆盖用户数据。不得运行破坏性seed、改正式密码、开放Docker socket或在现有Worker直接fit。

本轮最终复测：调度专项4 passed / 1 PG条件skip（126.62秒）；独立真实PG调度专项1 passed / 4 deselected（51.47秒），覆盖最终SQL公平排序与角色边界，集群已关闭；原清洗PG单项重试1 passed（115.17秒），原批次失败仍保留。最终Console lint、Nest数据桥接4项、隔离Nest build及目标Ruff通过。修复Datasets未定义hasPerm：按experiments:read绑定权限选择器；Next最终结果见精确交接，不能沿用旧27页构建结果。扫描公平性还覆盖默认60秒周期下重试到点与新版本竞争。M0/M1/M2状态保持未整体完成。

最终隔离Next production build通过（exit0，28页，包含datasets与experiments），目录.test-runs/ml-web-build-b56bb40eaab44a51a7b4219112c713d9；日志.test-runs/ml-2131/next-build-final.log。已修复Datasets中未定义hasPerm，保留权限判断，未跳过类型检查。最终lint/Ruff/Nest数据4项/独立Nest build通过。失败历史、PG专项和CLI周期证据均保留；本轮浏览器业务链、真实LLM、业务容器训练、原件完整包复跑为NOT_RUN，不把构建或源码存在当作M0-M2验收。所有本次PG集群已关闭，周期测试子进程已回收，未启动常驻服务或部署生产。


## 2026-10-15正在续跑M0–M2
当前增量、失败证据和待验证项见[10月15日续跑记录](ML_CONTINUATION_20261015.zh-CN.md)。新增代码仍在验证，M0/M1/M2不标整体验收通过，生产训练关闭。旧段落是历史状态。

# 2026-10-15 运维接续

参考 [最新收尾记录](ML_REMAINING_20261015.zh-CN.md)。保留旧池配置与新镜像资格证据；取消/故障恢复已经真实容器验证。池仅本地有界生命周期，不允许自动开启生产；浏览器fixture启动和临时PG清理异常保留，不覆盖生产或共享本地服务。

