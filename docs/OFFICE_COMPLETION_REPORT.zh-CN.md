# 本轮办公套件交付与测试报告

更新2026-10-14。范围：Excel R2、PPT受控主题与普通源稿整理、Word双环境样本复核、输入文件选择与导航、Google本人会前邮件提醒。后端20261014-office1已发布；真实模型与原生环境验收分别记录，不以执行成功代替全部兼容性通过。

## 1. 已实现的用户行为

- 分析页先生成清洗/报表方案，用户可核对来源、关联/去重、日期、异常处理、指标和图表，保存revision后确认执行。
- 清洗支持有界CSV/XLSX、同结构追加、受控关联、trim/rename/cast/date/dedupe/filter/derive；显式精度与缺失策略，保留来源与对账。
- Excel交付report.xlsx、dataset.json、cleaned.csv、processing-log.json；原生表格/筛选、柱/线/散点图和可相加指标SUM合计。快照不会因手改明细自动重新清洗汇总。
- PPT内置emerald/slate/night主题，封面/章节/要点/双栏/总结，备注和快照页码；默认微软雅黑，Linux预览可能替代字体。支持实际分组结果的原生柱/线图，其他既有分析图明确为非原生图片。
- 普通PPT源稿以新副本统一标题/正文/表格字体字号，原位置/背景/强调保留，精确文字替换限定单run；不再无意追加一套新文稿。长内容超容量拒绝而非截断。
- 上传区只展示本次选择；历史库折叠、主动选取，有大小/时间信息。已提交任务另有来源记录，六个输入不会悄悄移出最早文件。
- Office/分析/资料卡片可导航；概览API Keys、Playground会话、成员、本月调用可进入相应页面。
- Calendar按明确确认写入本人email reminder，Google负责定时发送；回执显示配置验证和提醒时刻，不冒充实际收件。

## 2. 实际架构与逐文件变更

Python计算：`app/workbench/data/{contracts,readers,engine,workbook,api,schema,workflow}.py`；PG方案/版本表FORCE RLS，计划hash/24h有效期、幂等、输入SHA校验和成果/终态原子提交。`app/workbench/ppt/render.py`封装固定版式、保守容量、源稿预检/保留检查和程序数值图表；`workbench/contracts.py`新增PptOptions/Slide布局。`workbench/workflow.py`复用模型规划，实际分析结果由程序注入图表，不允许模型自造verified_analysis；既有办公v3也补原子终态提交。

Nest：`modules/agents/data-plans.controller.ts`与签名路由；`modules/calendar/calendar.service.ts`新增提醒合同、过去触发时刻阻断、explicit overrides、回执核对及旧幂等参数兼容。Next：`Workbench.tsx`、`DataPlanReview.tsx`、workbench/page、dashboard/page、calendar/page。权限由服务/RLS执行，不靠隐藏按钮。

共享目录ML对话已新增M0数据桥接。部分已进入集成源包；这是数据准备接口，训练未开放。其范围与独立测试见[ML M0交接](ML_M0_HANDOFF_STATUS.zh-CN.md)，不将办公发布当作M0整体完成或ML上线证据。

## 3. 自动与隔离验证证据

| 检查 | 实际结果/限制 |
| --- | --- |
| 全Python（PPT加入后） | 85 passed / 4 skipped，105.53秒；4个PG依赖案例在本机无指定库而skip，不记本地通过 |
| 最后来源标签/办公/PPT专项 | 24 passed，90.87秒；与全套重叠，不相加 |
| PPT编辑操作合同修复后专项 | 26 passed，83.23秒；覆盖PPT/工作台/Word编辑及type→op兼容、未知与冲突操作拒绝；Ruff通过 |
| Ruff | app/tests通过 |
| API tsc / Next lint / Next production build | 通过，27页面；包含并发ML数据准备页，不代表训练可用 |
| API对话回归 | 7 passed |
| 日历/票据回归 | 8 passed，覆盖email override、关闭default、非法/过去提前时间、幂等/unknown与票据 |
| 数据桥接签名回归 | 2 passed，权限不继承agent:read、查询签名绑定 |
| 生产镜像独立PG临时库 | 4 passed；真实API/Worker角色、RLS、确认重启与原子版本提交；没有用业务库测试 |
| 生产镜像无网络Word | 目录/页码/对象/PDF检查通过 |
| 生产镜像无网络PPT | 2页、原生值30.15/8.75、Linux PDF检查通过 |

早期默认沙箱造成网络/进程可见性/构建目录受限，正常获准环境复测通过；不把受限失败算产品通过。第一轮PG新用例错误假设Worker下一次领取必为该任务，修正有界等待后通过，未因此修改生产队列。

## 4. Excel真实模型与双环境样本

线上任务`3f7e25e2-0578-4d3a-90fa-7b2ed6089459`：真实DeepSeek规划→检查→确认/重复确认→执行→四文件签名下载/逐文件SHA核对。6输入行→4结果行，前导零ID保留，A30.15/B8.75/总38.90。用量2938 tokens、配置费率估价0.001431美元，不是完整服务成本。

早期任务`5dd8ffee-04d1-4c14-bdfe-1c1c0054e0b0`在确认前发现模型输出YYYY-MM-DD而执行器需strptime格式；新增确定格式别名转换和未知格式拒绝/回归，重跑新任务通过，不以手改方案冒充NL闭环。

固定黄金样本SHA：`c39f31eefba7bffae8539aaef65035c07561386a22334c3aafeb66eb697224da`。Microsoft Excel16.0/build20430，WPS12.1.0.29158/兼容接口12.0。两套件已核对真实SUM、修改汇总后图表联动、保存重开、7页视觉与双向另存副本；hash链在`data/office-compat/excel-golden-sample.json`。

视觉检查实际发现并修正：异常页文字/来源截断、合计行漏出打印范围、图表右边裁切。失败证据保留在final-microsoft/final-wps，修复后release-*目录另立hash记录。通过仅属于此双区域柱状图快照样本，其他客户文件/透视/动态刷新/高阶公式不自动继承。

## 5. Word与PPT原生环境验证

Word来源为既有真实模型任务`a1b924b5-ca67-4b99-a728-4bde270b42a1`成果，SHA `456e3e7d5803af660ff2f39d4c2150f56de1e1478691ab64feb933189e73f140`。WPS与Microsoft均完成目录更新、1张行内图片/1个表格、2页、文字编辑、保存重开；两页实际检查目录1/2、居中图片、页眉页码和正文，无丢失。双向副本功能及最终视觉复查完成；中途失败与复测hash见8.4。

PPT最终微软雅黑六页样本SHA `e3ae9567d3eceb6cef9012092deaf0df9c8131fdc9bb962afe55ed7a941de37c`。两套件及双向副本已通过文字编辑、1个原生图表30.15/8.75、保存关闭后重开与每页视觉检查。该用例未证明所有客户字体、品牌模板、动画或图表数据工作簿编辑；广泛支持矩阵和完整R3仍待后续。不能把固定样本通过改为全产品accepted。

WPS接管三个通用Office ProgID，本机测试器检查真实版本/程序路径，Microsoft通过专用PID和原生对象模型连接，不改注册表。PowerPoint隐藏自动化实例关最后文稿后会退出，测试器在新专用微软进程重开，避免对已断开对象假操作。只操作合成副本，不关闭用户原件/恢复文件；底层测试曾有连接/导出/生命周期失败，未计成功。

## 6. 日历与邮件提醒验收标准

[配置、使用及排错手册](CALENDAR_EMAIL_REMINDER_SETUP.zh-CN.md)已补完整OAuth/Calendar API/精确回调、32字节加密key、Testing有效期、会前分钟、Google侧规则和实收邮件核对。原配置文档混入的API Key示例已移除，不轮换已有生产加密密钥。

已获用户授权：本人Google OAuth＋一条无参加人合成会议和一次本人邮件测试。实际生产检查configured=true、connected=false，脚本在创建前停止；用户随后确认无法连接Google。尚未创建任何测试会议，尚无提醒回执及收件证据。网络恢复后由本人完成OAuth，再运行一次自测并填写实际收件时刻。API override验证只算排入Google，不等于邮件送达。参加人自己的提醒、任意邮箱与周期邮件是范围外。

## 7. 发布与恢复

Excel先前发布：后端`20261013-data1`，前端`dpl_DGP7PM4nsDBtmNmnTvzooRYvK8Ab`，alias agent.purelamp.uk。最终集成候选`20261013-office2`已完成镜像/独立PG/Word/PPT隔离检查。发布前数据库备份实际还原验证，迁移是增量，不跑Console bootstrap/seed，不修改密码/DNS/OAuth密钥；保留同机docsage服务。

最终生产启用和Vercel deployment ID、有限线上PPT/文件区/导航/日历提醒验收将在下面追加。文件与密钥灾备、完整工业容量/强沙箱、各种Office版本矩阵未因此完成。当前是有证据的受控办公试点，不称所有工业级门槛已满足。

## 8. 最后集成验收记录

### 8.1 发布

后端已从20261013-office2升级到`/opt/agent-workbench/releases/20261014-office1`。候选镜像隔离PG 4 passed（5.34秒）、Word目录与两页PDF、PPT两页与原生数值30.15/8.75检查通过；发布前备份226972字节，临时库实际还原验证通过。执行API健康，两个Worker及Console API启动成功。没有运行生产seed、改变账号密码或OAuth配置。

前端保持READY部署`dpl_9ToF2ngEDAsckZWsQtznN8ULpGQM`（https://agent-workbench-20261011-lro48palg-purelamp.vercel.app），正式别名https://agent.purelamp.uk。此后端修复不需要重复发布前端。

收尾只读检查：API及Worker的Compose working_dir均为20261014-office1；公网`/api/v1/health/ready`返回status=ok、database=up、redis=up，执行容器healthy，两个Worker运行。同机docsage-py API/Web仍healthy。8份办公说明与README已同步至该release并逐文件SHA核对；就绪探针证明依赖连通，不证明外部Google邮件送达。

### 8.2 真实浏览器

登录当前组织后，实际点击Office/数据分析/资料整理三个入口，分别进入/office、/analytics、/workbench?kind=pdf；资料页确认为PDF工作类型。Office页历史库初始折叠；搜索合成文件synthetic-plain.pptx，主动选择后本次输入0→1，移出后1→0且未删除历史文件。概览四项数字分别实际点击进入/api-keys、/playground、/members、/usage。页面证据在`data/ui-acceptance/office-input-selection.png`；这些检查证明导航与选取，不代替全部业务权限测试。

### 8.3 PPT真实模型修复

早期生成任务4850d9a0-f592-4f85-9bae-c9a0bae01086成功，源稿编辑任务f919cacb-f2b4-4f5e-ba40-4fbf7628a55d失败：模型输出type=replace_text，执行器要求op。新增严格操作联合合同，仅兼容明确的单独type别名，未知/冲突字段拒绝；单工作表sheet=null按默认处理；PPT总结根据实际编辑日志产生。源文件未被覆盖。修复后重新以自然语言生成新任务，非手改方案复测。

| 2026-10-14真实模型用例 | 任务ID与结果 |
| --- | --- |
| 六页PPT生成 | c13dd3dd-1861-4953-8930-a781732d3c1e：completed，实际页数6；4520 tokens/2110 micro USD |
| 原稿字体整理与精确替换、不追加 | 4c7e3d21-8a06-4f2a-84e9-238727cc31fa：completed；仍6页且每页对象数保留、首标题替换为合成复核报告；4374 tokens/1530 micro USD |
| CSV实际计算→六页原生图表 | da1203ba-fbe3-4315-966a-724b5c2cf5f5：completed；图表类别A/B，值30/10与计算一致；4748 tokens/2279 micro USD |

三个任务均验证签名下载、逐文件SHA和ppt-edit-log.json，结果位于`data/ppt-live-acceptance/<任务ID>/`。金额是配置费率估价，不等于完整服务成本。本次新生成三份成果未逐份重跑原生双环境，不能继承固定黄金样本的兼容性结论。

### 8.4 原生环境边界

Word与PPT基线均在Microsoft/WPS执行并保存重开。PPT基线双方6页视觉、Microsoft另存→WPS的6页视觉检查完成，未见文字裁切或原生图表丢失。第一次WPS→Microsoft PPT自动化连接失败，保留failed_or_blocked。2026-10-14在新专用实例重试，`microsoft/ppt-wps-to-ms-recheck`完成原生数值、文字编辑、保存重开及6页逐页视觉检查；输入hash7661fe6f752a6f79aa8d30fc896982a79a3a925ed30bd13196494932cae528a8，另存hash0e3f174ccd73482ba8a521208802f86006187206f3331afd3388a36c37d2175b。微软隐藏实例退出后的cleanup_note不等于文档功能失败。

Word Microsoft→WPS两页视觉检查完成；第一次WPS→Microsoft功能通过但目录前出现额外“Dd”，该副本仍记visual failed。检查原WPS输入无该文字，异常在微软输出首次出现。使用同一输入hashda4f74d4f42dd00bc6c1865f79689e0d9fa6f790663297f7a4f95f77bcf53e9b重新启动专用实例，`microsoft/word-wps-to-ms-recheck`功能和2页视觉均通过，没有额外文字；新副本hashe5934afaa384e23c20b3fadaa133d90bb3592e12b9a4c3cbd9c7a91f23360ac1。暂不能确定第一次额外文字的原因，不删除失败记录。没有修改用户原件；重复追加的合成验收临时文字属于测试器的编辑步骤。客户文件仍需独立hash绑定的兼容性验收。
