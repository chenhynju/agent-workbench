# Agent Workbench

自然语言办公与数据分析工作台：制作/修改 Word、Excel、PPT，整理文本 PDF 与会议纪要，生成 VBA 源码，并用 pandas、NumPy、seaborn、Matplotlib 交付真实分析结果。保留原证据调研和独立审批流程。技术栈：Next.js/React、NestJS/Prisma、FastAPI/LangGraph、PostgreSQL 与 Redis。

当前代码状态、主要功能复测与未完成项见[2026-10-26项目状态报告](docs/PROJECT_STATUS_20261026.zh-CN.md)。以下日期记录是历史交付证据，不能代替最新生产业务验收。

生产入口：[交付工作台](https://agent.purelamp.uk/workbench)、[办公](https://agent.purelamp.uk/office)、[分析](https://agent.purelamp.uk/analytics)、[日历](https://agent.purelamp.uk/calendar)。默认 DeepSeek 已实际调用；其他方案需完整配置和验收。Google 日历需用户 OAuth 授权，VBA 交付源码而非服务器运行宏，扫描 PDF OCR/音频转写当前未实现。

2026-10-13：Office/PDF/纪要/VBA 源码与真实数据分析五条合成任务链通过；5.46MB/7万行签名直传、下载hash和重放拒绝通过。当前为受控试点版本，不宣称全部工业级门槛已完成。

- [Office与数据工作流实施设计](docs/OFFICE_DATA_EXECUTION_DESIGN.zh-CN.md)
- [后续四阶段详细设计与双Office验收](docs/OFFICE_DATA_DESIGN_INDEX.zh-CN.md)
- [Word编辑R1交付、操作与测试](docs/WORD_R1_DELIVERY.zh-CN.md)
- [实际详细设计](docs/OFFICE_IMPLEMENTATION_DESIGN.zh-CN.md)
- [测试报告与未验收项](docs/OFFICE_TEST_REPORT.zh-CN.md)
- [操作手册](docs/OFFICE_OPERATION_MANUAL.zh-CN.md)
- [测试人员执行手册：步骤、数据与验收标准](docs/TESTER_MANUAL.zh-CN.md)
- [机器学习与PyTorch实施设计及新对话交接](docs/ML_IMPLEMENTATION_HANDOFF.zh-CN.md)
- [一站式数据与AI平台增量需求](docs/DATA_AI_PLATFORM_REQUIREMENTS.zh-CN.md)
- [平台详细设计：算法、治理、存档与Agent](docs/DATA_AI_PLATFORM_DESIGN.zh-CN.md)
- [平台测试与验收规格](docs/DATA_AI_PLATFORM_TEST_PLAN.zh-CN.md)
- [平台使用方法（拟实现功能）](docs/DATA_AI_PLATFORM_USER_GUIDE.zh-CN.md)
- [ML本地增量：数据治理与独立计算核心（阶段未完成）](docs/ML_IMPLEMENTATION_REPORT.zh-CN.md)
- [ML实际测试记录与未测项](docs/ML_TEST_REPORT.zh-CN.md)
- [ML当前功能操作说明](docs/ML_OPERATION_MANUAL.zh-CN.md)
- [ML开发与运维记录](docs/ML_RUNBOOK.zh-CN.md)
- [ML/DL产品、18任务试跑及通用深度学习规划存档](docs/ML_DL_PRODUCT_AND_TRIAL_ARCHIVE.zh-CN.md)
- [ML/DL 35项开发清单](docs/ML_DL_DEVELOPMENT_CHECKLIST.zh-CN.md)
- [ML/DL算法目录、任务限制与通用深度学习路线](docs/ML_DL_ALGORITHM_CATALOG.zh-CN.md)
- [2026-10-26算法扩展、真实计算证据与上线门槛](docs/ML_ALGORITHM_EXTENSION_20261026.zh-CN.md)
- [已集成ML/DL算法全覆盖实测：41项矩阵与MLP效果/恢复](docs/ML_DL_FULL_COVERAGE_TEST_20261026.zh-CN.md)
- [数据分析/版本体验设计与问题修复交接](docs/DATA_UX_FIX_20261026.zh-CN.md)
- [M0–M2收尾与M3首批实现、实际测试和剩余门槛](docs/ML_M3_IMPLEMENTATION_STATUS.zh-CN.md)
- [Google Calendar 配置](docs/GOOGLE_CALENDAR_SETUP.zh-CN.md)
- [日历会前邮件提醒配置与验收](docs/CALENDAR_EMAIL_REMINDER_SETUP.zh-CN.md)
- [2026-10-14 办公交付、线上测试与未通过项](docs/OFFICE_COMPLETION_REPORT.zh-CN.md)
- [可编辑 Word/PPT 模板与自然语言指令](templates/office-starter/v1/README.zh-CN.md)
- [模板交付与验证范围](docs/OFFICE_STARTER_TEMPLATES.zh-CN.md)
- [模型备选、商业与交付评估](docs/MODEL_BACKUP_AND_DELIVERY.zh-CN.md)

浏览器经同源代理访问控制台 API；API 校验组织/权限后用短期签名调用执行服务。任务在独立 Worker 中推进规划、检索工具、撰写、评审、人工审批与完成。生产执行表 FORCE RLS、独立检查点 schema、两 Worker 租约与数据库锁、用量/费用账本、任务幂等与审批报告哈希均已实现。

## 本机启动

```powershell
cd D:\appspace\agent-workbench
node scripts/fullstack.mjs
```

访问 http://127.0.0.1:3100/agents 。开发账号 `member@acme.dev`、`reviewer@acme.dev`、`owner@acme.dev` 密码均为 `12345678`，仅用于本机演示。member 创建问题和证据，reviewer 核对报告引用后批准/拒绝；创建者不能自审批。

安装、配置与使用见 [FULLSTACK.md](docs/FULLSTACK.md)。模型配置在不归档的根 `.env`：DeepSeek 默认已调通；Qwen、ChatGLM、自定义供应商留有空白 key。生产不使用演示密码。

## 部署与验收

前端部署在 Vercel，后端在腾讯云 Docker。生产配置模板 `.env.production.example`，后端部署包 `compose.backend.yaml`；完整部署方案 `compose.production.yaml`。迁移管理员与运行角色分离，生产密钥只放服务器私有配置。

2026-10-12：生产服务器 HTTPS API 登录、真实 DeepSeek 报告与独立审批通过；生产备份在临时库还原通过，32 表行数与 Agent FORCE RLS 验证成功。弗吉尼亚 Ubuntu 24.04 后端已上线；公网浏览器登录、真实报告、独立账号审批与 JSON 导出通过。当前状态、运维与边界见 [PRODUCTION.md](docs/PRODUCTION.md)。

SQLite 单 Worker 是开发兼容模式；不得把开发 `start.ps1` 或旧 `compose.yaml` 当作生产发布包。生产启动拒绝 SQLite 和缺失价格/密钥的真实调用。

原始要求单独保留：[原始需求](docs/ORIGINAL_REQUIREMENTS.zh-CN.md)；派生产品目标：[产品需求](docs/PRODUCT.zh-CN.md)。
