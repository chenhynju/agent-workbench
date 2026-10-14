# 办公与数据分析：实际实现设计

更新：2026-10-13。本文记录当前实现；OFFICE_ANALYTICS_DESIGN 与 FILE_MAP 是演进提案，不能把其中所有模块视为已实现。

Word R1追加：字体／标题层级／独立行内图片／页眉页码／TOC／摘要与受控副本编辑已上线，原正文替换改为保留run格式。固定UNO脚本更新目录／页码，生成同一排版会话PDF；字段与Microsoft Word验收分开。实际边界和59项回归记录见WORD_R1_DELIVERY.zh-CN.md，下表早期Word基本描述不代表新增功能全部范围。

## 产品与成功标志

| 能力 | 已实现方式 | 成功标志与边界 |
| --- | --- | --- |
| Word/PPT/Excel | 自然语言→结构化计划→固定文档工具→原生文件→LibreOffice转换 | 文件可打开/编辑；原输入保留；指定文本或单元格修改生成新文件。复杂版式无损保留不承诺 |
| VBA | 模型生成/解释/修改.bas及安装测试说明 | 源码交付；不执行宏；未在Microsoft Office编译，不能称运行验收通过 |
| PDF | pypdf正文/书签及页码→模型概括→Word/Markdown/提取JSON | 文本PDF与书签提取；扫描件拒绝伪造正文。单文件提取限200页、100000字符，模型当前使用每来源最多16000字符 |
| 会议纪要 | 会议文字→议题/决定/待办/负责人/期限 | 未提供信息标待确认，不为风格问题阻塞；没有音频录制/ASR |
| 数据分析 | 模型AnalysisPlan→pandas/NumPy实际计算→seaborn/Matplotlib | 指标来自程序；分组、筛选、统计、日期分桶和六类图；受控操作，不运行任意生成Python |
| Google Calendar | OAuth/忙闲/草稿/明确确认/创建/回执核对 | 已配置与已授权分开；真实创建必须有用户授权；不把发出邀请称为全员接受 |

工作台 /workbench、办公 /office、分析 /analytics、日历 /calendar；旧证据调研 /agents 保留。

## 实际文件与职责

| 文件 | 当前职责 |
| --- | --- |
| app/workbench/contracts.py | TaskRequest/AssetRequest/WorkPlan/AnalysisPlan，限制输入和输出规模 |
| app/workbench/api.py | 上传、文件列表、任务创建/查询、成果、取消；权限与幂等 |
| app/workbench/schema.py | wb_assets/wb_outputs、索引、API/Worker授权及FORCE RLS |
| app/workbench/storage.py | UUID目录、路径边界、原始文件hash |
| app/workbench/process.py | 仅派发固定文件工具，精简环境、超时；不传模型/数据库凭据 |
| app/workbench/runner.py | 文件解析、pandas/NumPy计算、绘图、Office副本生成、重算与转换 |
| app/workbench/workflow.py | 工作流v3、模型计划缓存、真实结果、成果登记、取消和租约检查 |
| app/worker.py | 兼容旧图v1/v2；执行新办公v3；复用心跳、租约和PG锁 |
| app/providers.py | 配置、endpoint allowlist、固定模型快照；routing_stage与账本stage分别处理 |
| console/.../agents/workbench.controller.ts | 公开工作台、类型验证、下载与上传ticket入口 |
| console/.../agents/upload.controller.ts | 短期签名直传/直下载，上传先验ticket再接收文件 |
| console/.../agents/agents.service.ts | 内部HMAC、nonce、短期ticket、内容hash与路径白名单 |
| console/.../calendar/calendar.service.ts | OAuth、AES-GCM token、忙闲、事件、未知结果对账 |
| console/.../calendar/calendar.controller.ts | 日历公开接口与同浏览器绑定callback |
| console/.../calendar/calendar.module.ts | 服务注册 |
| console/apps/web/src/components/workbench/Workbench.tsx | 文件、任务、结果、模型选择、修订与预览 |
| console/apps/web/src/app/(app)/calendar/page.tsx | 自然语言会议草稿、七天列表、确认和回执 |

上表 console/... 指 console/apps/api/src/modules/。平台仍是Next.js/NestJS/FastAPI/LangGraph/PG，没有并行引入另一套Agent框架。

## 数据与执行

复用 runs/events/model_calls。workflow_version=3 的input保存目标、类型、assets、outputs、context、parent_id和provider；旧报告入口不显示新任务，避免旧Report类型解析新成果。

wb_assets：tenant、owner、文件名、路径、hash、大小、解析概要；wb_outputs：run_id、文件名、mime、路径、hash、validation。API查询受租户/SELF约束，Worker持服务角色。子表成果继承父run访问范围。

CalendarConnection保存组织/用户、AES-GCM加密token；CalendarAction保存参数hash、确定性事件ID、状态和回执。RLS同时限制组织与用户，组织管理员不能默认读取别人的日历token。

任务创建返回202；Worker处理。计划缓存避免恢复时无条件重调模型；成果run_id+name唯一，恢复登记幂等。新的“修改/补充”创建parent_id关联的新任务，不覆盖原输入或历史成果。

当前没有完整job级沙箱服务、对象存储、多步骤增量checkpoint或Skill市场；固定工具子进程的资源限制不能等同于可运行任意不可信代码的强隔离。

## 文件传输

Vercel仅承载页面和小型控制请求。10MB文件直接发api-agent：
1. 已登录用户请求upload-ticket，绑定组织、用户、文件名、大小、SHA-256、用途、nonce和60秒有效期。
2. 浏览器携ticket向后端直传；Guard先验证授权，接收后验证内容hash/大小。
3. HMAC调用执行API；相同nonce只接受一次；解析成功才登记文件。
4. 专用Caddy路径限12MB，其余API仍保留既有限额。

下载同样采用60秒、单成果范围的ticket和一次性nonce，执行API再次检查父任务可见性与文件hash。大文件不经Vercel响应代理。token不包含模型/数据库/Google凭据；日志不打印token/body。

## 数字、图表与Office正确性

模型指定方法，不负责真实汇总。生成的分析工作簿使用实际结果表，避免模型另填数字。聚合列别名映射到实际列，不能静默把柱状图降级成表格图片。随机库和环境受固定依赖约束；导出的analysis.py使用原文件source.csv/source.xlsx，可在安装依赖后重跑。

XlsxWriter默认公式缓存为0；已将新公式缓存置空以触发LibreOffice重算，再检查结果错误。实际测试SUM(100,200)缓存为300。不是通用Excel引擎：支持函数白名单，外链/DDE/网络公式被拒绝；复杂模板仍需要单独兼容验证。

原生文件结构检查后做PDF转换；标记rendered只代表转换成功，不代表每页视觉效果经人工验收。当前没有完整自动溢出/遮挡评分。VBA不在LibreOffice或服务器执行。

## 日历行为

站点登录与Calendar OAuth独立。state加密且绑定短期HttpOnly/SameSite=Lax浏览器cookie、PKCE、组织/用户和到期时间；callback验证成员仍有效。token加密保存，仅日历服务使用。

用户确认标题、时间、时区、参与人和通知范围才创建。创建前只复查本人已授权primary日历，不承诺所有参与人空闲。事件ID由组织、用户、requestId确定，参数hash防止同动作换参；超时记unknown，通过get事件核对，不盲目重复发送。

当前外部写是事务前登记动作、事务外HTTP、事务后回执；不具备完整专用outbox后台调度、自动未知对账、会议室/在线会议链接、改期/取消流程。客户端重试通过显式reconcile。

## 模型与费用

DeepSeek默认方案已有真实Office、分析、PDF、纪要与VBA调用证据。新增provider需完整key、model、完整chat/completions URL、host allowlist、美元输入/输出价格。未完整配置选项禁用；任务保存选择和模型路由快照。备选key存在不等于模型质量通过评测；没有自动跨供应商failover。

模型费用来自已有reserve/settle账本，工作台显示自身用量；“用量与配额”新增Agent账本卡，与对话控制台分别计量。不能拿对话0值称Agent免费。模型账本的待核对预占明确显示；搜索/执行/存储统一费用仍是后续门槛。

## 工业化判断

当前适合受控演示和客户试点，不能称已达到完整工业级。未完成：目标客户语义评测、全页视觉质量、Office/VBA真机、Google授权后的实际日历、负载/SLO、强沙箱、异地文件备份恢复、留存删除、统一费用和长PDF完整阅读。

参见测试报告及交付/商业评估。功能已上线、单次验收通过、可对真实客户承诺SLA是三个不同结论。
