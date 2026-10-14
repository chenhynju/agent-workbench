# 全栈 Agent Workbench

## 结构与边界

`console/` 是从 `D:\appspace\githubdesgin\catalog\ai-llm\llm-console` 拷贝的独立副本。原项目保持不变；未复制 `.git`、实际环境文件、数据库或构建产物。

- React/Next.js/TypeScript：登录、组织、权限管理，以及 `/agents` 工作台。
- NestJS/Prisma/PostgreSQL：登录身份、成员资格与角色权限。每次 Agent 请求重新校验组织成员身份。
- Python/FastAPI/LangGraph：独立持久化执行服务与 Worker。生产任务/事件使用 PostgreSQL FORCE RLS；检查点独立 schema；两个 Worker 使用租约、心跳与数据库锁。SQLite 保留为单 Worker 开发模式。
- 浏览器 → 同源 Next 代理 → NestJS → 短期签名 → FastAPI → Worker。内部密钥不发送给浏览器。

内部签名绑定 HTTP 方法、路径、请求正文摘要、组织、用户、权限、数据范围、过期时间和随机 nonce。请求只接受一次。模式为 bridge 时不接受旧的访问令牌认证。

审批绑定报告 SHA-256；创建者不能批准或拒绝自己的报告，OWNER 也不能绕过。SELF 数据范围只可见创建者自己的任务；审批角色使用 ALL 范围。取消/重试/审批的用户身份在运行事件中记录。

## 启动

已安装依赖的 Windows 项目：

```powershell
cd D:\appspace\agent-workbench
node scripts/fullstack.mjs
```

首次运行自动创建独立本地 PostgreSQL、迁移、最小权限应用角色、演示数据和 FORCE RLS；发现已有用户/组织时拒绝覆盖播种。之后启动 API、Worker 和 Web。首次缺少构建产物时自动构建。

服务地址：

| 服务 | 地址 |
| --- | --- |
| 工作台 | http://127.0.0.1:3100/agents |
| 控制台 API | http://127.0.0.1:3101/api/v1 |
| 内部执行 API | http://127.0.0.1:8080 |
| 独立数据库 | 127.0.0.1:55435 |

演示账户密码均为 `12345678`：

| 账号 | 用途 |
| --- | --- |
| member@acme.dev | 创建任务、查看自己的任务、取消或重试 |
| reviewer@acme.dev | 查看组织任务、审批他人的报告；不能创建任务 |
| owner@acme.dev | 组织管理、任务管理；仍不能自审批 |
| owner@globex.dev | 第二组织的隔离验证 |

这些账户与数据库密码是本机合成演示配置，不是生产账户。所有服务绑定本机；此启动脚本不能用于公网生产部署。Ctrl+C 关闭服务并保留数据。

新机器安装：

```powershell
uv venv
uv pip install -r requirements.lock -e '.[dev]'
cd console
pnpm install --frozen-lockfile
cd ..
node scripts/fullstack.mjs
```

真实模型设置根目录 `.env` 的 `AGENT_MODE=live`、`MODEL_URL`、`MODEL_KEY`、`MODEL_NAME` 后启动。需要兼容 JSON 输出和 function calling。原 LLM Console Playground 的用量账本与 Agent 调用尚未统一，Agent 费用不能从该账本推断。

## 验证

```powershell
cd D:\appspace\agent-workbench\console
pnpm lint
pnpm test
pnpm test:agents
pnpm build
# 全栈服务启动后，使用本机演示账户创建专用验证任务
pnpm test:fullstack
```

Python 单元/集成验证在根目录 `.venv\Scripts\python.exe -m pytest -q`。全栈测试走浏览器同源代理和真实登录/成员校验，不绕过 RBAC 或使用直接管理员数据库连接访问业务 API。

## 当前实现与验收边界

已完成 PostgreSQL 执行库与 FORCE RLS、持久化检查点、双 Worker、预算预留/结算、供应商路由、独立审批、签名防重放和 HttpOnly 会话。Agent 模型费用具有独立账本，不与 Playground 用量混用。

DeepSeek 已通过生产服务器真实调用；Qwen、ChatGLM 只通过模拟协议测试，配置了空白 API key 项。可选 Tavily 搜索已实现，但无真实 key，因此尚未验收联网搜索。用户提供的证据 URL 只作引用标签，不会被任意抓取。

2026-10-12：云端 HTTPS API 上的两账号登录、真实报告、独立审批通过；备份恢复到独立临时库通过。后端已迁移弗吉尼亚，实际公网登录、真实报告和独立账号审批通过；17 项公网 API 检查通过。详细部署、运营与未完成项见 `PRODUCTION.md`。

SSO、生产邮件、长期记忆、PR 发布、自动下单、外部动作对账、集中监控告警和负载/故障注入测试仍待完成。执行事件尚未同步到控制台 `/audit`。
