# 办公交付与数据分析 Agent：需求分析及详细设计

日期：2026-10-12；状态：设计提案，未实现、未验证。本轮只新增设计文档，不创建业务 py/ts 文件、不安装依赖、不更改数据库或部署。本文件深化 AGENT_SERVICE_REQUIREMENTS.zh-CN.md；本轮两个方向替代该文档的“仓库维护”近期主线。原始要求保留。

配套文件：OFFICE_ANALYTICS_FILE_MAP.zh-CN.md，给出逐文件职责、前端页面和实施依赖。

## 1. 本轮输入与选择

用户提供的方向：
1. 写各种 PPT、做各种 Excel、预定会议等典型办公场景。
2. 用自然语言管理关系型/文档型数据库及大数据/数仓，包括 MySQL、PostgreSQL、MongoDB、Hive、Spark SQL、Flink。
3. 用自然语言调用 NumPy、pandas、seaborn、Matplotlib 等，一句话生成分析与可视化。

选择 1 和 3。共同产品目标：用户给目标和授权资料，系统完成计算、文档制作及会议安排，交付可编辑、可验证的成果。

理由：数据分析结果可直接进入 Excel/PPT；办公制作也能独立使用；会议把交付延伸到实际工作安排；共享身份、文件、计算、成果、审批和 Skill 底座。数据库管理涉及不同查询语言、权限、迁移、集群管理与执行模型，Flink 尤其包括有状态流作业生命周期，不能用一个“SQL 工具”概括。本轮不设计该方向实现，不假设所有数据库可统一接入。

“各种”是长期覆盖目标，不是首版无限兼容承诺。明确支持矩阵、拒绝与降级行为，后续通过真实任务扩展。

## 2. 当前仓库核对与复用边界

已核对：Python app/api.py、graph.py、worker.py、store.py、db.py、security.py、providers.py、usage.py、migrate.py；NestJS agents、auth、usage、realtime、Prisma；Next.js agents 页面、lib/agents.ts、Sidebar.tsx、next.config.js。

当前 graph.py 是报告规划→检索→写作→评审→批准的固定图。worker.py 只接受 workflow_version 1/2，终态绑定 approved/report；api.py 输入和返回类型为证据报告；security.py 按方法/路径较粗地推导权限。不得只在前端增加 PPT 按钮而保留这些假设。

当前 PostgreSQL/SQLite 兼容层以字符串替换 SQL；新设计默认 PostgreSQL，采用显式仓储，不把复杂新查询塞进字符串替换。旧报告与 SQLite 开发模式维持兼容，扩展功能在不满足运行条件时明确不可用。

当前前端每 3 秒轮询；Next.js 同源 rewrite；内部 API 是短期 HMAC bridge。复用身份与签名机制，但扩展到白名单路由、动作权限、资源及内容哈希，不把用户提供的 tenant 或 object_key 作为可信输入。

不假设现有 Socket.IO 能直接满足新任务权限与 Cookie 身份：当前网关按组织房间及握手 JWT 设计。第一阶段复用增量轮询，后续单独实现受 Cookie 认证、按任务权限过滤的 SSE。

## 3. 用户、成果与价值验证

| 用户 | 原有工作 | 本产品交付 | 用户验收 |
| --- | --- | --- | --- |
| 运营/财务分析人员 | 合并表格、核对指标、做周月报 | 口径说明、Excel、图表、PPT | 关键指标正确，文件可编辑，复核时间减少 |
| 产品/咨询人员 | 从资料组织提案、汇报、培训材料 | 结构化内容、品牌模板 PPT、备注与来源 | 信息完整、叙事清晰、无需重做排版 |
| 行政/项目经理 | 查空闲、跨时区协调、发邀请 | 候选时间、待批准会议草稿、创建回执 | 时间/参与人准确，没有重复邀请 |
| 数据分析人员 | 重复写 pandas/绘图脚本 | 可复现分析、代码、数据派生、图表 | 能检查方法，重跑与修订结果 |
| 团队管理员 | 管权限、敏感数据与工具成本 | 连接、政策、使用记录、Skill 版本 | 资源授权和支出可控制 |

价值不能只以 Token 或任务数量衡量。试点记录：人工基线时间、Agent 运行时间、等待/复核/修改时间、最终接受率、错误种类、每次完整交付成本。

## 4. 场景与支持矩阵

### 4.1 办公：PPT

P0：周/月报、业务提案、竞品对比、培训讲义；中英文；16:9；选择内置模板/主题；8–20 页；支持文字、形状、表格、柱/线/饼图、图片；按页修改、演讲备注、来源页。

P1：品牌变量、上传模板的受支持元素提取、复用已有页、双语两份输出、16:9/4:3、有限原生图表、议程与会议材料关联。

P2：更多专业模板、企业模板库、复杂布局、可访问性深化。宏、嵌入可执行对象、任意动画、所有外部字体/模板原样兼容不在首版承诺内。

成果标准：文字/表格/形状可编辑；支持的图表用原生 PPT 图表；复杂统计图以 SVG/PNG 嵌入，明确图表本身不是完全可编辑。不得把整个页面截图当作“可编辑 PPT”。

缺资料时只生成标注待补项的草稿，不补造财务数字或引用。纯文本资料由模型组织；数字资料来自固定分析结果，不由模型重新计算。

### 4.2 办公：Excel

P0：新建预算/计划/库存/销售汇总表、合并清洗、汇总/分组分析、受支持公式、数字格式、冻结窗格、过滤、简单图表；预览工作表和公式；下载 XLSX。

P1：模板填充、已有工作簿受控编辑、数据验证、条件格式、有限跨表公式和 Sheet 级修订。原输入只读，输出为新文件。

支持矩阵：CSV、XLSX 为首发；Parquet 为分析 P1；XLS/XLSM 需专门兼容评估，拒绝执行宏。首版不承诺透视缓存、VBA、复杂外链、Power Query、所有插件及布局无损保留。

新建工作簿用 XlsxWriter；读/检查/有限编辑用 openpyxl。后者不计算公式，前者默认不计算结果：公式链必须由受支持重算器或隔离 LibreOffice 重算，验证公式错误与缓存。可由已验证确定性计算写入简单公式缓存，但不能把它称为通用 Excel 重算。无法可靠重算时显示“未验证公式结果”，不能作为完整验证交付。

### 4.3 办公：会议

P0：Google Calendar 单一供应商；单次会议；时长/时间范围/时区/工作时间/参与人；查询授权可见的忙闲；提出候选；预览；明确批准后创建，返回真实事件 ID 与状态。Google 登录与日历 OAuth 分开；已有登录账号不自动获得日历权限。

P1：Microsoft 365、在线会议链接、受支持会议室资源、改期、取消与回执；递归会议先做明确有限支持。不同供应商能力由 capability 显示，不能只改 provider 字符串。

重要边界：未授权参与人标记 availability_unknown，不承诺全员无冲突；忙闲查询不锁时段；创建前复查，复查仍有竞争窗口；会议室 pending/declined 与 event created 分开；发出邀请不等于被接受。会议链接异步创建失败时显示链接待处理，不伪造地址。

P2：跨组织资源、复杂周期、组织级审批政策。无日历连接时可生成 ICS 草稿下载，但不得显示“已预约/已发送”。

### 4.4 数据分析与可视化

P0：CSV/XLSX；字段解释、质量诊断、过滤/分组/聚合、日期趋势、Top N、占比、简单相关性；柱/线/散点/直方/箱线图/热力图；数值摘要、限制、原始计算过程与下载。

P1：多表关联、Parquet、置信区间/抽样比较、更多 NumPy 操作、自定义 Python 分析、seaborn 多面板；可复现脚本和运行环境锁文件。

P2：预测/建模需单独数据泄漏、基线和样本外评测；不以“有 NumPy”表示有可靠预测能力。本轮不提供无限大数据计算，不接 Hive/Spark/Flink 作业。

核心原则：“一句话”降低操作门槛，不消除数据与授权条件。已有数据与明确目标时直接执行；日期/币种/营收口径、Join key、因变量等缺失且会影响结论时进入 waiting_input。纯风格选择可用明确默认并允许修改。

## 5. 两个独立场景与组合旅程

A 办公独立：输入项目材料 → 选 PPT/Excel/会议 → 补充必要信息 → 草稿 → 验证 → 预览修改 → 文件下载/批准外部动作。

B 分析独立：上传数据 → 输入“按月份看销售趋势和异常” → 数据质量/口径 → 执行 → 指标/图表/方法 → 修改/下载。无需为了画图强迫生成 PPT 或预约会议。

组合：“分析三个地区销售数据，生成 Excel 和 12 页月报，下周安排 45 分钟汇报会。”
1. 创建父任务，解析为分析、文件制作、会议三条子工作项。
2. 文件校验、口径补充；缺失值/退款/币种由规则处理或询问。
3. 数据分析产生 AnalysisResult 和 MetricRef；PPT/Excel 只引用确定的指标与图表。
4. Excel 与 PPT 可并行制作；分别验证并版本化。
5. 已连接日历时可独立查询候选时间；未连接时显示授权需求，不阻塞文件下载。
6. 用户批准具体会议参数；系统复查忙闲、提交并核对事件回执。
7. 父任务显示各交付物状态；会议失败不能让文件成果消失。只有必需工作项全完成才 completed，部分成功标记 completed_with_issues。

“批准会议”不自动批准上传报告附件。外部共享文件单独绑定目标、版本、权限和批准；初期邀请不自动附带私有下载 URL。

## 6. 需求清单与验收

P0/P1 是版本顺序，不把 P1 误作放弃。目标覆盖 1/3，首版聚焦受支持矩阵。

| ID | 优先级 | 需求及规则 | 验收例 |
| --- | --- | --- | --- |
| COM-01 | P0 | 目标输入与场景分类 | 能选办公/分析/组合；无法执行时解释缺失能力 |
| COM-02 | P0 | 澄清与口径版本 | 缺营收/币种定义时询问；答复绑定任务修订，不悄悄改旧结果 |
| COM-03 | P0 | 文件上传/隔离 | 文件完成验证才 available；越权、伪扩展名、超额被阻止 |
| COM-04 | P0 | 持久化运行与预算 | 重启可恢复；步数/费用/时间上限阻止新调用 |
| COM-05 | P0 | 私有成果与版本 | 生成不要求第二账号；版本对比与下载 ACL；外部共享按规则审批 |
| COM-06 | P0 | 可见错误与部分成果 | 取消/失败保留可用成果；不把 created 当作 validated |
| PPT-01 | P0 | 大纲与模板内容分离 | 大纲可修改；改变模板不改指标；每个引用指标可追踪 |
| PPT-02 | P0 | 可编辑 PPT | 实际打开检查文字/表格可编辑；图表编辑范围显式说明 |
| PPT-03 | P0 | 实际渲染与排版检查 | 页数/溢出/字体/遮挡检查；修复后重渲染，不能只检查 JSON |
| PPT-04 | P1 | 页级修订/品牌模板 | 按 artifact_version+slide_id 更新；旧版本保留 |
| XLS-01 | P0 | Excel 制作与数据格式 | 关键值与计算结果一致；日期/币种/百分比不混淆 |
| XLS-02 | P0 | 公式与重算验证 | 空分母、#REF!、#DIV/0! 检出；不显示默认 0 为真实结果 |
| XLS-03 | P1 | 工作簿修改 | 修改指定 Sheet/范围；保留范围外受支持结构；不支持特性先报告 |
| MTG-01 | P0 | 日历连接与授权 | OAuth state/PKCE、最小 scope、撤销；Google sign-in 不代替授权 |
| MTG-02 | P0 | 候选时间与忙闲 | 用户时区正确；未知参与人/资源状态清晰；DST 歧义需澄清 |
| MTG-03 | P0 | 审批创建 | 批准参数哈希与有效期匹配；创建前复查；按钮重复点击不重复事件 |
| MTG-04 | P0 | 回执与对账 | 超时→unknown；核对服务端事件，不能盲目再次提交 |
| MTG-05 | P1 | 会议链接/改期/取消 | 事件 etag/版本冲突提示；更新改变参数须重新批准；取消后核对供应商状态 |
| ANA-01 | P0 | 数据概要/质量 | 行数、字段、空值、重复、单位、取值范围及抽样说明 |
| ANA-02 | P0 | 分析计划与计算 | 固定数据版本；结果由真实计算产生；无数据不编数字 |
| ANA-03 | P0 | 指标与图表 | 坐标、单位、聚合和筛选可查；绘图数据与摘要一致 |
| ANA-04 | P0 | 可复现交付 | 数据摘要、操作计划、环境版本、随机种子、代码/日志（脱敏）可下载 |
| ANA-05 | P1 | 多表关联 | 校验 key/基数/重复/行数变化；多对多放大需确认 |
| ANA-06 | P1 | 自定义 Python | 隔离执行允许 NumPy/pandas/seaborn/Matplotlib；无网络、无宿主权限、有限修复 |
| ANA-07 | P1 | 统计质量 | 最小样本、缺失与抽样策略；相关性不写成因果；拒绝不成立推断 |
| SK-01 | P0 | 精选 Skill 包 | 固定 hash/版本/依赖，内部可信发布；不提供任意脚本市场 |
| SK-02 | P1 | 发布评测与回退 | 新旧版本冻结任务对比；撤回不抹掉历史执行证据 |
| SEC-01 | P0 | 服务端授权与安全执行 | 文件、任务、成果、日历连接按 tenant+actor+visibility 校验 |
| SEC-02 | P0 | 敏感信息最小化 | 默认发送 schema/聚合/脱敏样本而非完整表；完整正文发送有明确授权 |
| OPS-01 | P0 | 备份/清理/监控 | 备份恢复包括成果与配置；任务/对象到期清理且不误删活跃资源 |
| EVAL-01 | P0 | 冻结评测与试点 | 数字、文件、排版、预约、恢复、安全分别评分 |

## 7. 架构决策

### 7.1 组件

保留 Next.js + NestJS + FastAPI/LangGraph + PostgreSQL。新增对象存储、专用沙箱执行器、独立 Node 文档渲染入口、隔离 LibreOffice 转换/重算进程、日历动作 Worker。

```mermaid
flowchart LR
    U[用户浏览器] --> N[Next.js 页面]
    N --> C[NestJS 控制 API]
    C --> P[FastAPI 执行 API]
    P --> W[Python Worker与工作流]
    W --> S[隔离计算与文档沙箱]
    S --> O[私有对象存储]
    C --> A[审批与日历动作 Worker]
    A --> G[日历供应商]
    C --> D[控制面 PostgreSQL]
    P --> E[执行面 PostgreSQL]
    W --> E
```

D/E 表示逻辑 schema/角色边界，可共用 PostgreSQL 实例，不要求额外建两台数据库。运行代码的执行节点与身份/数据库隔离；现有单台小服务器不能直接承诺沙箱并发容量。

### 7.2 状态与数据权威

- Python agent_data：Run、revision、work item、事件、文件资产、dataset version、计算结果、artifact version、sandbox job、模型/工具调用账本。Python 是这些状态唯一写入方。
- NestJS/Prisma：组织身份、日历连接及加密凭据、会议草稿/审批/动作回执、模板/Skill 目录和发布版本。NestJS 是外部日历动作唯一执行方。
- 运行固定目录/Skill 快照，引用 content hash；可用目录缓存不是运行状态真相。
- 统一用量页面从两个账本获取带来源的摘要，读失败显示部分数据；不复制出第三份可变账本。后续需要仓库化统计时用不可变流水+幂等摄取。
- 控制与执行面不能跨事务双写。TaskRef 与 Run ID 在请求前确定；outbox+幂等传送，回执同步 eventual consistency，定期对账；不依赖 RPC 成功推断事务成功。
- 初期增量轮询：event_seq 单调递增，cursor 分页；不依赖 wall-clock 排序。P1 SSE 断线后用 Last-Event-ID 回补。

### 7.3 执行策略

P0：模型生成结构化 AnalysisSpec，调用已审核操作（读、过滤、聚合、排序、透视、绘图）；这些操作实际调用 NumPy/pandas/seaborn/Matplotlib。透明导出由操作计划生成的脚本。常见任务直接执行，无必要审批不额外阻塞。

P1：允许模型为不在受控操作范围内的任务生成 Python；代码和授权清单检查后送隔离 executor，真实执行并观察 traceback；最多两次修复；验证结果后交付。不能把 AST/import 黑名单当作隔离；沙箱无数据库/日历/模型 key、无宿主挂载、默认无网络、进程/内存/磁盘/输出限额。支持库从预构建镜像固定，不在任务中任意 pip install。

模型负责目标、解释、结构和工具选择；确定性程序负责数值/文件/外部动作。供给的表格、网页和模板都是不可信数据。

### 7.4 Agent 与 Flow 分工

分析 Agent 决定方法与图表；办公 Agent 决定文档结构；会议 Agent 形成 MeetingSpec 和候选。它们可以是隔离上下文的子流程，不必首版变成三个常驻进程。

文件校验、执行权限、数值核对、成果验证、会议审批/复查/对账是确定性 Flow。并行仅用于独立文件生成/图表；指标定义一次，避免多个 Agent 各算一份互相矛盾。单 Agent 基线与多 Agent 实测比较后再选默认策略。

## 8. 业务契约（设计，不是已实现 API）

| 契约 | 关键字段 | 验证与版本 |
| --- | --- | --- |
| TaskSpec | goal, kind, asset_ids, deliverables, locale, timezone, budget, policy_version | tenant/actor 来自身份；不能由客户端覆写；revision 固定 |
| DatasetVersion | source_hashes, schema, mapping, row_count, quality, sensitivity, recipe_hash | 不可变；更改清洗规则产生新版本 |
| AnalysisSpec | dataset_version, measures, dimensions, filters, operations, chart_specs, assumptions | 字段存在、单位、Join 基数、允许操作校验 |
| AnalysisResult | metrics(metric_id/value/unit/precision), tables, chart_data, warnings, provenance | 由沙箱结果生成；确定值存 Decimal/可解析数值，不只存文字 |
| WorkbookSpec | template_version, sheets, ranges, formulas, chart_refs, style | 公式 allowlist/依赖图；引用 metric_id，不由模型重新写金额 |
| DeckSpec | theme_version, slides(slide_id/layout/blocks), chart_refs, metric_refs, notes, sources | 文本/尺寸/资源限额；来源与数据版本固定 |
| MeetingSpec | connection_id, calendar_id, title, attendees, duration, window, timezone, location, conference | 参与人来自用户/授权目录，不猜邮箱；时间使用 ISO+IANA |
| ActionApproval | action_id, action_version, parameter_hash, actor, policy_version, expires_at | 哈希包括邀请/共享范围；过期、变更、撤销均失效 |
| ActionReceipt | provider, event_id, request_id, status, etag, checked_at, errors | 提交中/成功/未知/失败区分；不暴露 token |
| ArtifactManifest | artifact_id, version, type, object_ref, sha256, lineage, validation, expires_at | 写入后 HEAD/校验→available；不接受任意 object key |
| ExecutorJob | run/work item, epoch, image_digest, inputs, command_profile, limits, expected_outputs | 工具白名单与版本；executor 返回也需 schema/文件验证 |

Currency：金额采用 Decimal 或最小货币单位；禁止直接用 float 累计并只在最后四舍五入。通用矩阵与图表可用浮点，定义容差。

## 9. 文件输入、数据分析与可视化设计

上传过程：NestJS 鉴权→Python 建 asset pending→返回短期 PUT URL→浏览器上传→提交 finalize→服务端校验 size/hash/MIME→扫描→沙箱解析→available。不能因客户端说“上传完成”就可信；跨域 CORS 只给所需来源/方法；上传 URL 无法公开读取。

不可支持签名条件的对象存储用受限上传网关；签名 URL 不是权限永久凭证。URL 泄漏直到过期仍有效，若需即时撤销下载，使用认证代理。

初始试点限额建议：每文件 20MB、每任务 5 文件、展开后 200MB、累计 100万行/200列、PPT 20页；这些只是待容量测试确认的上限。超过内存估算拒绝/分块处理，不能默认全部 read_csv 载入。预览 100–200 行、明确为样本。

处理链：格式探测→编码/分隔符→类型候选→日期/单位/缺失值→字段映射确认→规范 dataset→统计结果。保留原始文件及转换 recipe，不把类型猜测写回原文件。

分析操作：filter/groupby/aggregate/pivot/join/date_bucket/top_n/distribution/correlation。日期桶使用业务时区；缺失值不默认当零；零分母为 NA+解释；同比需足够历史；Join 标记 one_to_one/one_to_many/many_to_one/many_to_many，计算行数放大和未匹配量。

图表：ChartSpec 描述数据源/编码/单位/标题/色板/聚合/抽样；bar/line/scatter/hist/box/heatmap；Matplotlib Agg 无 GUI 出图，seaborn 提供统计图；固定字体和主题；随机种子、图片尺寸和 DPI 固定。显示绘图实际数据，避免图与文使用不同口径。饼图类别太多建议替代，不无限堆图。

交付：PNG 优先；SVG 服务端净化或隔离 origin 且禁脚本/外链；PDF；summary.md；analysis.py；environment.lock；transform_recipe.json；metrics.json；表格 CSV/XLSX。代码下载不含凭据/绝对宿主路径/个人信息样本。

可复现级别：同输入 hash、recipe、image digest、随机 seed；浮点结果按容差、图像按尺寸/图数据与视觉阈值比较，不要求 ZIP 时间戳导致的文件 hash 完全相同。

## 10. PPT/Excel 制作与视觉 QA

PPT：输入材料/AnalysisResult→大纲→DeckSpec→JSON schema/引用核对→PptxGenJS 受控构建→PPTX→LibreOffice 隔离转 PDF→PNG 页预览→几何+视觉检查→有限修复→新版本。

PptxGenJS 在独立 Node CLI 容器执行，只接已校验 JSON 和受控素材；不用 NestJS API 进程执行模型脚本。素材 URI 必须是 artifact ref，解析到只读挂载；不得远程加载任意图片或文件。

排版检查包括文本测量、画布越界、正文与标题重叠、字体缺失、页数、图表单位；允许背景/形状的意图重叠，不能把所有 bbox 重叠都判错。视觉模型仅辅助；Office/LibreOffice 兼容差异用抽样打开验证。渲染失败不能只返回未检查文件并声称通过。

Excel：WorkbookSpec→受支持公式/范围校验→XlsxWriter 新建或 openpyxl 副本编辑→重算→错误/数值/引用验证→表格预览+打印页预览（适用）→manifest。模板编辑前做能力探测；复杂图表/外链可能不保留时先警告/拒绝，不隐式降级。

CSV/Excel 文本注入：以文本写入 =/+/-/@ 起始的非公式字段；只有 FormulaSpec 来源进入公式写入。禁止 DDE、外部工作簿链接等未支持公式。再根据导出格式选适当转义。

首批模板：销售月报、项目汇报、培训讲义 PPT；销售汇总、预算计划、任务跟踪 Excel。模板 package 包含字体/主题/schema/示例/QA，内容与品牌布局解耦。

## 11. 会议调度、外部动作与恢复

所有日历读取/写入由 NestJS CalendarModule 持凭据执行；Python 只发结构化 read request/MeetingSpec。凭据不进 LangGraph state、模型上下文、executor 或日志。

OAuth：与站点登录独立连接；state 绑定用户/组织/redirect allowlist；PKCE；refresh token 加密，密钥轮换；最小 scope；callback 后连接写入 Prisma；撤销阻止新调用。不同租户不能复用连接 ID。

read-freebusy：时间窗口有限，按用户可见资源查询；供应商拒绝/某日历错误逐项标记 unknown。返回模型的是区间与能力，默认不发日历事件正文。候选满足工作时间、时长与明确约束；参考用户 timezone，不按服务器 timezone。

create 流程：draft→waiting_approval→approved→rechecking→dispatching→succeeded/failed/unknown。参数变化/审批过期→重新批准；忙闲变化→needs_reschedule。审批时显示实际日期、双方时区、参加者、是否发邀请、是否建会议链接、连接账号。

NestJS 事务写动作+批准+专用 outbox；独立 calendar.worker.ts 派发。Google 使用符合规则的客户端事件 ID，加内部 action hash 扩展属性；Microsoft 支持时用 transactionId。供应商机制不保证所有动作恰好一次，应用仍核对。

网络超时：记 unknown，按固定 event ID/transaction 标识和已知回执查询；确认不存在且安全时才能重试。重复按钮使用同一个动作 ID；定期 reconciliation 处理未知。

online meeting：会议链接字段可能异步；P1 状态 conference_pending，不把 event created 当 conference_ready。资源房间 response 分开；部分参加人状态不能说“全员预约成功”。

update/cancel：读最新 etag/版本；展示影响参加者通知；重新批准；遇冲突保留用户修改，不覆盖别人更新。Google/Microsoft 具体条件请求能力在适配器里封装并实测。

回传任务：NestJS 动作回执 outbox→Python signed internal receipt→更新对应 work item；重复回传幂等。若回传失败，日历端真实状态仍保留可查询；任务进入 syncing/needs_reconciliation。

## 12. 运行状态、事件和错误

新运行版本（拟 v3）独立于旧报告版本：created、queued、running、waiting_input、waiting_approval、recovering、cancel_requested、completed、completed_with_issues、failed、cancelled、needs_reconciliation。已有 awaiting_approval/resume/rejected 在旧版本兼容，不自动重解释旧任务。

child item 有 queued/running/validated/failed/blocked/cancelled；artifact 有 generating/validating/available/failed/expired；meeting action 独立状态。

事件：task.created、asset.available、question.requested、answer.accepted、analysis.completed、artifact.generated、artifact.validated、action.proposed、action.approved、action.receipt、budget.exhausted、task.cancel_requested。只发用户可见摘要和结构化数据，秘密和内部模型推理不进入事件。

revision 是不可变输入与配置快照；修订会重新验证受影响的依赖项。例如改图颜色不重算数据，改退款口径重算分析→Excel/PPT；改会议参加人不重新计算销售指标。每个成果 lineage 指向 revision/数据/模板/代码版本。

租约：现有 worker_id/lease 加 claim_epoch 单调 token；丢租约停止派发；executor 完成回执仅在 epoch 匹配时提交。不能只因 Worker 持有 advisory lock 就认为远程 job 已停止。沙箱 heartbeat/status 用 job ID 恢复；回执未知不立即重跑。

错误码示例：ASSET_NOT_READY、UNSUPPORTED_FEATURE、SCHEMA_AMBIGUOUS、INSUFFICIENT_DATA、SANDBOX_TIMEOUT、OUTPUT_INVALID、FORMULA_UNVERIFIED、RENDER_FAILED、CONNECTION_REVOKED、AVAILABILITY_UNKNOWN、APPROVAL_EXPIRED、ACTION_UNKNOWN、REVISION_CONFLICT、BUDGET_EXCEEDED。UI 每类给出可行下一步。

## 13. API 设计

所有公开路径以下省略 /api/v1；Auth/Org/Permissions guards 按既有模式使用；资源权限另查 owner/data scope。POST 写操作需 Origin/CSRF 检查、幂等；修订用 If-Match/version。内部路径 /api/... 仅 bridge/服务身份可用。

| 路径 | 方法 | 输入/输出与职责 |
| --- | --- | --- |
| /workbench/capabilities | GET | 支持矩阵、连接/模型/执行器状态与限额 |
| /workbench/tasks | POST/GET | TaskSpec→202 id；列表分页/filter；Python 权威 |
| /workbench/tasks/:id | GET | 任务、工作项、revision、成本、成果摘要 |
| /workbench/tasks/:id/events | GET | after_seq+limit→可回放事件；第一版轮询 |
| /workbench/tasks/:id/answers | POST | question_id+revision+回答；复核过期问题 |
| /workbench/tasks/:id/revisions | POST | base_revision、目标修改→新 revision |
| /workbench/tasks/:id/cancel | POST | 请求取消，返回实际状态，不承诺撤销外部动作 |
| /workbench/tasks/:id/retry | POST | 指定失败工作项和base_revision；拒绝unknown外部动作；新attempt预算校验，不重跑已成功动作 |
| /workbench/assets | GET | 按租户/SELF分页列出可见资产、扫描与到期状态 |
| /workbench/assets/uploads | POST | 文件声明→asset_id+PUT ticket |
| /workbench/assets/:id/finalize | POST | 上传回执→扫描/解析任务 |
| /workbench/assets/:id | GET | 格式、大小、可用状态、脱敏概要 |
| /workbench/datasets | GET | 固定数据版本摘要列表；来源与访问权限过滤 |
| /workbench/datasets/:id | GET | 固定数据版本/质量/字段 |
| /workbench/datasets/:id/preview | GET | sheet/columns/offset/limit；限制分页 |
| /workbench/tasks/:id/analysis | GET | AnalysisResult、图数据、recipe/验证摘要 |
| /workbench/artifacts/:id | GET | 逻辑成果、latest_available指针与可见版本列表；不将generating版本作为latest_available |
| /workbench/artifacts/:id/versions/:version | GET | manifest/验证与预览引用 |
| /workbench/artifacts/:id/versions/:version/download | POST | 短期 URL 或认证下载；不接受任意存储 key |
| /workbench/templates | GET | 可用类型/品牌/能力与版本 |
| /workbench/calendar-connections | GET | 列表与状态，秘密不返回 |
| /workbench/calendar-connections/:provider/authorize | POST | 建 OAuth state→URL |
| /workbench/calendar-connections/:provider/callback | GET | 验证 code/state→连接→前端结果页 |
| /workbench/calendar-connections/:id/disconnect | POST | 撤销连接及待执行动作 |
| /workbench/meetings/candidates | POST | MeetingSpec→候选；幂等缓存只读结果 |
| /workbench/meetings | POST/GET | 建草稿/列出用户可见动作，不发邀请 |
| /workbench/meetings/:id | GET/PATCH | 草稿详情/更新；approved 参数更新使批准失效 |
| /workbench/meetings/:id/approve | POST | 哈希/版本/有效期校验→批准并入 outbox |
| /workbench/meetings/:id/reconcile | POST | 授权触发状态核对，不直接再创建 |
| /workbench/meetings/:id/change-proposals | POST | P1 改期/取消草稿→再审批 |
| /workbench/skills | GET | 能力目录与发布版本 |
| /workbench/skills/:id/versions | GET/POST | P1 版本草稿/评测/发布按明确动作端点分离 |
| /workbench/skills/:id/versions/:version/evaluations | POST/GET | 请求/查询固定版本评测；不直接执行未审核包 |
| /workbench/skills/:id/versions/:version/release | POST | P1 发布审批，必须有符合政策的评测回执 |
| /workbench/skills/:id/versions/:version/withdraw | POST | P1 撤回新任务准入；历史结果保留；运行中任务按政策处理 |

执行 API 不允许 NestJS 透传任意路径；common/services/execution-client.ts 白名单。所有内部回执带 body digest、nonce、expires、service identity，不用普通用户 agent:manage 代替系统回执权限。

内部白名单建议：/api/workbench/tasks及其明确子资源、/api/workbench/assets、/api/workbench/datasets、/api/workbench/artifacts、/api/workbench/receipts；NestJS内部日历读/提案只允许 /internal/workbench/calendar/freebusy 与 /internal/workbench/calendar/proposals。服务身份带audience、tenant、actor、run_id、action、expires，控制端反查run/task归属和连接权限；签名合法不等于业务允许。不得接受请求任意destination/host/path。

## 14. 数据模型与迁移

Python/agent_data 新表：
- task_revisions(run_id,revision,input_snapshot,policy/model/skill/template snapshot,input_hash,base_revision)。
- work_items(id,run_id,revision,kind,dependencies,status,required,result_ref)。
- assets(id,tenant,owner,object_key,sha256,size,type,status,sensitivity,expires_at)。
- task_assets(run_id,asset_id,revision)，附 tenant 与复合 FK，防跨租户引用。
- dataset_versions(id,tenant,asset_refs,schema,quality,recipe,hash,status)。
- analysis_results(id,run_id,revision,dataset_version,result_object_key,summary_hash,validation)。
- artifacts(id,tenant,run_id,kind,logical_name)；artifact_versions(id,artifact_id,version,object_key,hash,lineage,validation,status)。
- sandbox_jobs(id,run_id,work_item,claim_epoch,image_digest,status,limits,input_manifest,output_manifest,heartbeat)。
- tool_calls(id,run_id,revision,tool/version,args_hash,status,cost,request_ref,result_ref)。
- receipts_inbox(id,tenant,action_id,receipt_version,payload_hash,processed_at)，回执去重。

runs 添加 kind/current_revision/workflow snapshot/预算/cancel_requested/claim_epoch/result_summary；events 添加 event_seq/type/结构化摘要（旧 stage/detail 兼容）。每个子表显式 tenant，复合 FK 防错连，RLS 同时校验租户/任务 SELF。Worker 广泛读取能力是服务信任边界，必须执行任务级检查；FORCE RLS 不自动隔离 privileged worker 允许的全部租户。

NestJS/Prisma 新模型：CalendarConnection（所属用户/组织、provider/account/scopes/state）、CalendarCredential（独立加密内容，仅服务读取）、MeetingDraft/MeetingAction（版本、规范参数、task_ref、hash、状态）、ActionApproval、ActionReceipt、CalendarActionOutbox、TemplateVersion、SkillVersion、SkillEvalRun。

已有 Outbox 存在，但不得未经检查复用其业务假设。设计专用 CalendarActionOutbox，审计日志在同事务 SAVEPOINT 写入。权限配置与菜单、后台注解、前端 hasPerm 同步。

执行迁移沿用 app/migrate.py 管理员入口，改为版本化有序迁移（新 migration package）；Prisma 独立迁移；迁移管理员与运行角色分离。旧 v1/v2 数据及 checkpoints 不重写，v3 启用新 schema/version 后再接流量。

## 15. Skill 设计

内部精选包：data-profile、data-analysis、chart-design、spreadsheet-build、presentation-build、meeting-schedule。每包包含 SKILL.md、适用场景/拒绝条件、references、可选 templates/scripts、冻结 evals。文件清单在配套文档。

平台 manifest 是扩展契约，包含 version/hash/inputs/outputs/tools/scopes/image_digest/cost_limits/license；不误称为通用 Agent Skills 标准字段。注册 Skill 不自动给工具权限，实际权限=用户授权∩组织政策∩工具能力∩任务资源。

Skill 注册/检查/评测/发布分离；已开始任务使用固定版本。可信管理员也不能通过 Skill 在宿主执行任意脚本。P1 API/MCP 服务暴露提交/查询/成果，不开放任意命令工具给外部用户。

## 16. 前端信息架构

新主页 /workbench 为用户任务入口；/office 和 /analytics 为两个独立工作台。共用任务详情与成果预览；不是两个重复聊天页。旧 /agents 保留为证据调研入口。

页面职责、组件、请求与状态详见配套文档。核心设计：页面首屏给任务输入、真实成果样例、可用能力；任务页展示“下一步需要你做什么”“已完成什么”“能下载什么”；模型调用/内部日志放次级详情。

图表屏展示指标卡/图/口径/可复现记录；PPT 屏展示页缩略图+主预览+页级修改；Excel 屏展示 Sheet/范围/公式/验证；会议屏展示双方时区、候选、真实批准内容和回执。无权限、空数据、部分失败、连接撤销、版本冲突必须有明确 UI。

## 17. 部署、安全与运维

- 控制 API/执行 API/Worker/计算沙箱/文档渲染/日历动作 Worker 职责分离；先单专用执行节点，后根据压测扩展。
- Python 与 Node 镜像固定 digest、依赖锁定、预装库和字体；LibreOffice 使用每 job 独立 user profile，无网络，超时终止进程树。
- 沙箱不持对象存储主密钥；executor broker 拉受授权输入并挂只读目录、回收受限输出。模型 key 留可信执行服务；日历 key 只在控制服务。
- 无 Docker socket 挂载到业务进程；宿主级 broker 权限隔离。面对不可信代码评估 gVisor/microVM 等强隔离及限制，普通容器不是充分证明。
- 文件扫描与解析本身也在隔离环境；对象存储加密/留存；日志隐藏签名 URL、token、个人样本；成果 download ACL 和缓存头明确。
- 模型发送默认摘要/聚合；用户能查看传输类别。授权日历读取不表示可把整个日历发模型。
- 指标：队列等待、执行时长、解析/分析/渲染/日历错误、公式未验证率、unknown 动作积压、成本、磁盘、清理失败、备份年龄。
- 备份覆盖 agent_data、Prisma 配置与加密凭据、对象存储；独立恢复演练；删除涉及所有派生文件、预览及索引，保留所需审计的脱敏最小记录。

## 18. 验收、容量与里程碑

所有数字为拟定门槛，不是当前测试结果。性能与费用须标注输入规模、模型、硬件、并发和网络。

| 类别 | 样本与验收 |
| --- | --- |
| 数据正确性 | ≥30 个正常分析样本+≥20 个异常样本；整数/货币精确，浮点按定义容差；缺数据拒绝/询问 |
| 统计表达 | 样本量/缺失/抽样说明完整；不把相关当因果；验证真实绘图数据 |
| PPT | 至少 3 类模板各 10 个样本；文件可编辑；逐页实际渲染；字体/溢出/内容与人工评分 |
| Excel | 至少 30 样本含跨表、空值、零分母；公式重算及错误检查；未支持输入拒绝 |
| 会议 | 模拟接口覆盖时区/DST/未知忙闲/冲突/超时/重复；专用测试日历真实创建、查询、撤销；不冒用普通生产日历测试 |
| 外部动作 | outbox 重投、Worker 崩溃、成功但回执丢失，验证不会盲目重复会议；承认未知状态 |
| 隔离 | 跨租户、文件 ID、路径逃逸、symlink、压缩炸弹、恶意公式、注入、代码逃逸样本及范围说明 |
| 恢复 | 计算/渲染/批准/回执阶段杀进程，验证 epoch/幂等/部分成果和状态 |
| 容量 | 专用节点先测 2–4 并发，资源门槛达标再增至 10；分别测 API p95、排队、计算和渲染耗时 |
| 成本 | 模型/搜索/沙箱/存储各类记录；未知明确；每类完整任务对比费用和人工复核时间 |
| 用户价值 | 3–5 名目标用户重复任务；至少记录接受/返工原因；不把样本推为市场统计 |

M0：当前模型/费用/菜单整顿与 API 契约，旧流程兼容。
M1：文件→分析→图表→可复现结果；内部 Skill、隔离与基本质量检查同时完成。
M2：Excel/PPT 生成、实际渲染、验证和修订；两个独立工作台均可用。
M3：Google 日历真实连接、忙闲、审批、创建、未知对账；组合任务闭环。完成此阶段才称第一版覆盖办公场景。
M4：Microsoft、模板副本编辑、自定义 Python、多表、Skill 发布评测；通过试点门槛后扩大客户范围。
M5：本地执行器、API/MCP 集成及有实测收益的多 Agent。

不在缺容量和用户试用证据时承诺工期/可用性 SLA。实施前先验证 PPT 渲染/Excel 重算、沙箱隔离、OAuth/会议对账三个风险。

## 19. 设计依据

- pandas 输入输出：https://pandas.pydata.org/docs/user_guide/io.html
- NumPy：https://numpy.org/doc/stable/reference/index.html
- seaborn：https://seaborn.pydata.org/tutorial.html
- Matplotlib 后端：https://matplotlib.org/stable/users/explain/figure/backends.html
- openpyxl 不计算公式：https://openpyxl.readthedocs.io/en/stable/simple_formulae.html
- XlsxWriter 公式缓存：https://xlsxwriter.readthedocs.io/working_with_formulas.html
- PptxGenJS：https://github.com/gitbrent/PptxGenJS
- Google 创建事件：https://developers.google.com/workspace/calendar/api/guides/create-events
- Google 忙闲：https://developers.google.com/workspace/calendar/api/v3/reference/freebusy/query
- Microsoft 创建事件：https://learn.microsoft.com/en-us/graph/api/user-post-events?view=graph-rest-1.0
- Microsoft 候选会议时间：https://learn.microsoft.com/en-us/graph/api/user-findmeetingtimes?view=graph-rest-1.0
- Skill 规范：https://agentskills.io/specification

这些资料支持设计方法与库/接口边界，不证明本项目实现或工业级验收已通过。
