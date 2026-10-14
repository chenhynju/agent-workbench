# LLM Console

大模型应用外围 Web 系统：**租户 API Key 分发 + 供应商/模型字典 + Playground 对话 + Token 用量与月度配额**。
在多租户内核（NestJS + Prisma + PostgreSQL RLS + Next.js）上裁剪而来，模型调用走 **OpenAI Chat Completions 兼容协议**，可接 OpenAI / DeepSeek / Groq / OpenRouter 等任何兼容端点。

## 技术栈

| 层 | 技术 |
| --- | --- |
| API | NestJS 10、Prisma 5、PostgreSQL 16（行级安全 RLS）、Redis、Socket.IO |
| Web | Next.js 14（App Router）、React 18、Tailwind、zustand、axios |
| 模型协议 | OpenAI 兼容 `/chat/completions`（fetch + AbortController 60s 超时，无重型 SDK） |
| 基础设施 | pnpm workspace、Docker Compose、GitHub Actions、embedded-postgres（本地零依赖起库） |

## 目录结构

```
apps/
  api/                 NestJS API
    prisma/schema.prisma   数据模型（身份 / RBAC / AI 六张表）
    prisma/seed.ts         演示数据（3 供应商 7 模型、Key、会话、9 天用量）
    scripts/
      start-postgres.ts    embedded-postgres 本地起库（端口 5435）
      create-app-role.ts   最小权限应用角色 llm_app（NOBYPASSRLS）
      enable-rls.ts        全表 RLS 策略
    src/modules/
      apikeys/             租户 API Key（sk-llm-…，仅存 sha256）
      ai-catalog/          GET /providers /models（全局字典，不启用 RLS）
      chat/                Playground 会话/消息 + 三阶段模型调用
      usage/               月度汇总 / 流水分页
      auth users organizations memberships roles invitations audit realtime
  web/                 Next.js 前端
    src/app/(app)/playground|api-keys|usage/
deploy/init-db.sql     生产库初始化（角色 + 授权）
docker-compose.yml     本地 PostgreSQL + Redis
```

## 快速开始

### 1. 安装依赖

```bash
pnpm install
```

### 2. 启动本地 PostgreSQL（任选其一）

```bash
# 方式 A：embedded-postgres，无需本机安装 PG（数据目录 ./.pgdata-llm，端口 5435）
pnpm db:start

# 方式 B：Docker
docker compose up -d
```

复制环境变量：

```bash
cp apps/api/.env.example apps/api/.env
cp apps/web/.env.example apps/web/.env.local
```

在 `apps/api/.env` 中至少填入一个供应商密钥（如 `OPENAI_API_KEY`）；不填也能启动，调用时会优雅失败并写一条失败用量流水。

### 3. 迁移、种子、角色与 RLS

```bash
pnpm db:migrate   # 需 DATABASE_ADMIN_URL（superuser）
pnpm db:seed      # 演示数据
pnpm db:role      # 创建 llm_app 最小权限角色
pnpm db:rls       # 启用全部 RLS 策略
```

> 生产环境应用使用 `DATABASE_URL`（llm_app）连接；迁移与种子使用 `DATABASE_ADMIN_URL`。
> llm_app 为 `NOSUPERUSER NOBYPASSRLS`，所有租户隔离必须通过 RLS 策略校验。

已有数据库升级用 `pnpm db:deploy` 应用已提交的迁移，再执行 `pnpm db:rls` 更新策略；不要运行 `db:seed`，种子脚本会清空业务数据。迁移通过 `DATABASE_ADMIN_URL` 执行。

### 4. 启动

```bash
pnpm dev    # api :3001，web :3000
```

演示账号：`owner@acme.dev` / `Passw0rd!`（Acme 组织，预置 5000 万月度 Token 配额、Key、两轮会话与 9 天用量）；
平台超管：`chenhynju@gmail.com` / `Passw0rd!`。

## 核心机制

### API Key 安全

- 明文格式 `sk-llm-` + 32 字节 base64url；数据库只存 **SHA-256 哈希**与展示前缀（前 16 字符）。
- 明文**仅在创建响应中出现一次**，前端弹窗提示复制后不可再取回；吊销立即失效、不可恢复。
- `ApiKeysService.verify(plaintext)` 通过事务内哈希 GUC 与 SELECT-only RLS 策略，只读取指定哈希的有效 Key，再在组织上下文中校验组织状态；返回值不含哈希。对外模型网关尚未接入。

### Playground 三阶段调用（`chat.service.sendMessage`）

1. **事务内**：锁组织行 → 校验会话/配额/并发 → 持久化 `PENDING` 用量记录并预占输入预算与输出上限 → 落用户消息。锁只持有到事务结束。同一会话最多一个执行中调用，组织最多四个。
2. **事务外**：原生 `fetch` 调用兼容端点，60 秒截止时间覆盖响应头与响应体读取。历史取最近成功的完整对话轮次，并按预算移除最早轮次；必要时降低 `max_tokens`。
3. **事务内**：按实际用量结算已存在的流水，释放预占，再落助手消息。调用期间删除会话仍保留/结算流水，回复返回 `sessionDeleted: true`。非 2xx 或缺密钥记 `FAILED`；超时、网络或无法解析的响应记 `UNKNOWN`，保留额度待核对。

### 配额与计费

- 组织级 `monthlyTokenQuota`（UTC 自然月 input+output 累计，0 表示不限）。准入同时扣除执行中和待核对的预占，跨月未核对的预占也保留；超限返回 429 `QUOTA_EXCEEDED`。
- 输入预算采用 UTF-8 字节数加消息开销，是文本兼容端点的保守估算，并非各供应商的精确 tokenizer。有效上游 usage 用于实际结算；成功响应缺少有效 usage 时按预占预算计量，并显示「用量估算」，不记为免费调用。供应商实际计量超出预算时如实入账，后续调用受剩余额度约束。
- `PENDING` 超过五分钟后，在该组织下次调用准入时转为 `UNKNOWN`，释放会话/并发占用但不释放 Token 预占。`UNKNOWN` 需运维核对供应商流水后修正，当前没有自动对账/退款或管理 UI。
- 模型单价存全局字典 `ai_model.pricePerMTokIn/Out`（美元/百万 token，Decimal(12,4)）；费用在落用量流水时用 `Prisma.Decimal` 计算。

### 多租户与权限

- 业务查询显式带 `organizationId`，事务内 `SET LOCAL app.current_org_id / app.current_user_id`，PG RLS（ENABLE + FORCE）为最后防御层。
- `ai_chat_message` 自身无 organization_id，RLS 策略通过父会话 `ai_chat_session` 继承隔离。
- `ai_provider` / `ai_model` 是**平台全局字典，不启用 RLS**（仅表级 GRANT）。
- 权限点：`playground:use` / `apikey:list` / `apikey:manage` / `usage:list` / `org:edit`，由菜单/角色体系下发，OWNER 全放行。组织重命名要求 `org:edit`，概览页入口使用同一权限。
- 所有写操作在 SAVEPOINT 内追加 `sys_oper_log` 审计。

## 环境变量

见 `apps/api/.env.example` 与 `apps/web/.env.example`。供应商密钥变量名与 `ai_provider.env_key` 一一对应；
新增供应商 = seed/后台加一条 provider 记录 + 部署环境配置对应密钥，无需改代码。

## 验证

```bash
pnpm lint
pnpm build
pnpm test              # 历史窗口、权限、请求竞争、响应体超时
pnpm test:integration  # 独立临时 PostgreSQL、真实 NOBYPASSRLS 角色、本地 HTTP 模拟供应商
pnpm db:verify         # 只读核对配置数据库的应用角色、AI 表 RLS 和迁移字段
```

集成测试不会连接 `.env` 配置的业务数据库；临时集群使用随机端口，结束后停止并清理。本地模拟验证不代表真实供应商、线上数据库或部署已验证。

## 后续可扩展方向

- 对外模型网关：用 `ApiKeysService.verify` 承接租户 sk-llm- 调用，做限流与配额扣减；
- 流式 SSE（`stream: true`）转发与 Token 增量计数；
- 供应商密钥改为平台侧加密存储（KMS/envelope encryption）的供应商管理 UI；
- Prompt 模板、微调任务、异步 Batch 等外围能力。
