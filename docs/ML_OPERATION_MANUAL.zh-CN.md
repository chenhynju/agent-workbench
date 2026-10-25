# ML功能实际操作说明

2026-10-26算法扩展：在“机器学习实验”选受治理数据版本→确认业务目标/预测时点→选回归/分类/探索→审阅候选与JSON方案→修订/确认hash→在合格独立CPU池执行。监督候选1–3个，另有Dummy；未完成新镜像认证的扩展算法会禁选。生产训练未开放；API接受方案不代表可执行。算法含义及数据限制见[算法目录](ML_DL_ALGORITHM_CATALOG.zh-CN.md)。

M3使用边界：首批MLP目前通过独立CPU计算验收，还没有公开API/页面或用户checkpoint上传入口。不要将TorchPlan交给旧办公Worker或旧sklearn池执行。当前进展见[M3首批实施状态](ML_M3_IMPLEMENTATION_STATUS.zh-CN.md)。

## 2026-10-15 操作补充

完整包包含已关联评审报告的四种附件和执行记录，附件缺失或 hash 不符会拒绝生成；结果不确定任务进入租约恢复，不自动重训。[本轮证据和继续入口](ML_REMAINING_20261015.zh-CN.md)。生产训练仍禁用。

## 2026-10-14 21:31续跑：调度公平性与真实周期验证

本次修复retention_supervisor冷却记录占满候选窗口、坏治理策略反复占用批次的问题；新增失败审计/冷却，CLI输出每轮扫描完成计数。10项Python通过/1项PG skip，独立进程后续定时tick另1项通过；Nest数据权限/签名4项、Console lint及隔离Nest build通过。真实PG批次4通过/1失败，失败是既有Office extract子进程50秒超时，不能称整批通过；独立集群已关闭。Next与失败清洗单项复测最终状态见[本次精确证据](ML_CONTINUATION_20261014_2131.zh-CN.md)。

启动核对发现18:24交接落后于18:30–19:31源码：独立调度、ML实验API/UI、proposal/agents、预算账本/租约和runtime/worker已存在，必须先验证现有实现，不能按旧记录重复开发；本次未验收其完整训练业务链。M0仍缺原始共享资产/备份策略与完整派生传播及剩余浏览器权限/团队切换；M1/M2仍未整体通过。没有安装常驻调度服务、生产部署或训练；Office共享实现未改。

## 2026-10-14已验证的本地治理操作

在数据分析上传CSV，审阅并确认清洗方案；成果生成后点击“用于机器学习：核对数据版本”。核验机器类型与来源hash，再填写字段角色、单位、标签定义、隐私、预测时点、用途和UTC保留截止时间，点击“发布治理版本”，页面应出现修订号与治理hash。返回或刷新仍保留治理记录。若首次保存422，请确认前端已含本轮治理字段投影修复。

到期数据读取和下载会被阻断；retention.py仅实现内部退役/清理核心，尚无面向用户的物理清理按钮或自动调度。上传原件和备份不会随当前清理核心自动删除。该页面尚不能启动完整ML实验。



## 2026-10-14续跑实际入口

本地`/datasets`需执行库v4及datasets:read，写字典还需datasets:manage和来源创建者；生产未部署。本轮临时3100服务已经关闭。独立构建、非破坏性新库fixture启动、合成容器复现与实际模型证据目录见[续跑操作与证据](ML_CONTINUATION_EVIDENCE_20261014.zh-CN.md)。这些是合成计算及本地隔离证明，缺客户原件清洗复跑；不可作为完整授权包。浏览器上传工具仍阻断，不绕过认证凑PASS。

## 2026-10-14本地增量入口

仅限包含本批源码、执行库schema v4及新权限的隔离本地/测试环境，生产未部署。`/datasets`选核验通过版本后可读治理记录；有datasets:manage且为来源创建者时，可填写字段定义、角色、单位、标签定义、隐私与预测前后时点，选择用途与UTC截止时间，然后“发布治理版本”。服务重核实际文件并持久schema/修订；409需刷新并重新审阅。普通角色不会因datasets:read自动获写权。

特征声明必须预测前已知；标签必须有来源/口径。保存用途授权不代表生产训练已启用。到期用途检查已实现，自动删除与派生清理尚未实现。实验页面/真实LLM规划/用户训练/业务预测/完整包尚不可用。

开发者可运行已存在的合成验收：

```powershell
cd D:\appspace\agent-workbench
$evidenceDir = '.test-runs/ml-manual-' + [guid]::NewGuid().ToString('N')
.venv/Scripts/python.exe scripts/verify-ml-core.py --output $evidenceDir
```

使用独立`.ml-venv`和requirements-ml.lock；输出真实模型/指标/预测/源码/hash。只证明合成计算，不能作为客户原件全链复现或资源池验收。内部模型不要提供给外来pickle上传入口。

日期：2026-10-13。当前只交付M0数据版本核对的第一批代码，未部署线上；以下操作需要运行包含本批代码的本地/测试版本。训练、预测与完整实验导出尚不可用，总体目标操作见[使用规格](DATA_AI_PLATFORM_USER_GUIDE.zh-CN.md)。

## 本地启动与权限

已有环境沿用根README与FULLSTACK说明：在项目根运行`node scripts/fullstack.mjs`。必须先重新构建改动的Nest和Next（在console运行`pnpm build`），不能让启动脚本复用旧dist/.next后以为新版已生效。不要将本机启动包用于生产。

新演示库的菜单模板包含datasets:read。已有库需增量注册：在`console/apps/api`使用明确的本地/测试`DATABASE_ADMIN_URL`运行`pnpm run db:register-datasets`；该脚本不清库、不运行seed、不轮换密码，只给OWNER登记新菜单。其他角色由OWNER在角色权限页分配datasets:read。不要为了补菜单执行`db:seed`。本批未自动修改当前用户数据库或生产权限。

## 查看数据版本

1. 登录并选择组织；有datasets:read可看到“数据版本”菜单。
2. 在数据分析中启用方案审阅，上传CSV/XLSX，检查并确认清洗方案，等待任务完成。
3. 点击“用于机器学习：核对数据版本”，页面按来源任务筛选并选中对应版本。
4. 查看机器数据核验、办公兼容、字段类型/缺失、文件sha、行hash、schema hash和来源。
5. 旧版本标verified_legacy时可核对但仍需schema回填；需要迁移/hash不一致/行标识错误会阻断，不能手工改文件继续使用。

机器核验通过与双Office兼容分别显示；保留策略、业务用途/时点尚待补齐，训练不开放。页面不返回原始训练行给浏览器，也不将profile自动发送给模型。

## 开发API

浏览器经同源`/api/v1/datasets`及`/api/v1/datasets/:id`到Nest；内部`/api/workbench/datasets`不可公开绕过Console。limit最多50，cursor为上一页next_cursor；run_id可筛选来源。没有agent:read的继承特权，需要独立datasets:read。所有详情仍校验来源run及SELF范围。

hash核验问题先检查已登记产物、来源和版本，不改hash掩盖变更。来源失效或保留策略缺失时不要将页面状态作为生产可训练证明。

本轮本地调度入口（必须显式设置本地测试AGENT_DB/WORKBENCH_DIR，或隔离测试库的AGENT_WORKER_DATABASE_URL；不要使用根.env或生产凭据）：

```powershell
.venv/Scripts/python.exe -m app.workbench.data.retention_supervisor --local-development --once
.venv/Scripts/python.exe -m app.workbench.data.retention_supervisor --local-development --interval 60 --batch 20
```

--once做一轮，周期模式需要操作者启动并负责停止。APP_ENV=production被拒；PostgreSQL要求非superuser、非bypassrls的agent_worker。retention_scan_completed processed=0表示已扫描但无候选。outputs_removed仅表示登记的版本成果已清理，remaining中的原始资产/备份/派生缺口仍须处理。失败详情仅记录错误码；冷却后重试，不会恢复退役访问。不用此CLI证明已安装自动运维服务。

本轮最终复测：调度专项4 passed / 1 PG条件skip（126.62秒）；独立真实PG调度专项1 passed / 4 deselected（51.47秒），覆盖最终SQL公平排序与角色边界，集群已关闭；原清洗PG单项重试1 passed（115.17秒），原批次失败仍保留。最终Console lint、Nest数据桥接4项、隔离Nest build及目标Ruff通过。修复Datasets未定义hasPerm：按experiments:read绑定权限选择器；Next最终结果见精确交接，不能沿用旧27页构建结果。扫描公平性还覆盖默认60秒周期下重试到点与新版本竞争。M0/M1/M2状态保持未整体完成。

最终隔离Next production build通过（exit0，28页，包含datasets与experiments），目录.test-runs/ml-web-build-b56bb40eaab44a51a7b4219112c713d9；日志.test-runs/ml-2131/next-build-final.log。已修复Datasets中未定义hasPerm，保留权限判断，未跳过类型检查。最终lint/Ruff/Nest数据4项/独立Nest build通过。失败历史、PG专项和CLI周期证据均保留；本轮浏览器业务链、真实LLM、业务容器训练、原件完整包复跑为NOT_RUN，不把构建或源码存在当作M0-M2验收。所有本次PG集群已关闭，周期测试子进程已回收，未启动常驻服务或部署生产。


## 2026-10-15正在续跑M0–M2
当前增量、失败证据和待验证项见[10月15日续跑记录](ML_CONTINUATION_20261015.zh-CN.md)。新增代码仍在验证，M0/M1/M2不标整体验收通过，生产训练关闭。旧段落是历史状态。

# 2026-10-15 使用入口增量

本地 `/datasets` → 数据版本治理 → `/experiments?dataset=<版本ID>`，规划/追问、修订确认、独立CPU训练、独立test、新版本预测、归档/复跑和报告的当前证据见 [最新收尾记录](ML_REMAINING_20261015.zh-CN.md)。入口未生产部署，训练只允许合格本地池，Office报告的兼容及最终版式仍需验证。

