# LLM Console — AI 编程指引

## 项目定位

大模型应用外围 Web 系统：租户 API Key（仅存哈希）+ 全局供应商/模型字典 + Playground（OpenAI 兼容协议）+ Token 用量/月度配额。
不实现模型推理本身；不引入 openai/aws 等重型 SDK，上游调用统一用原生 `fetch` 打 Chat Completions 兼容端点。

## 常用命令（均在仓库根执行）

```bash
pnpm install
pnpm db:start       # embedded-postgres，:5435，数据目录 .pgdata-llm
pnpm db:migrate     # prisma migrate dev（DATABASE_ADMIN_URL）
pnpm db:seed        # 种子数据
pnpm db:role        # llm_app 最小权限角色
pnpm db:rls         # RLS 策略
pnpm dev            # api :3001 + web :3000
pnpm lint           # api: tsc --noEmit；web: next lint
pnpm build
```

## 不可忽略的工程规则

- **多租户双保险**：应用层显式带 `organizationId`；事务内经 `PrismaService.withOrg/withOrgUser` 设置 GUC，RLS（ENABLE + FORCE）是防御层。新增租户表必须：schema 加 `organizationId` → `enable-rls.ts` 加策略 → seed TRUNCATE 清单登记。
- **无 organization_id 的子表**（如 ai_chat_message）：RLS 策略必须通过父表（ai_chat_session）子查询继承组织隔离，不能直接放开。
- **全局字典表** ai_provider / ai_model：不启用 RLS、服务里不要包 withOrg；应用角色靠表级 GRANT 访问。
- **上游调用必须在事务外**（chat.service 阶段2）：长耗时网络 IO 不得持有 PG 事务；密钥取 `process.env[provider.envKey]`，缺失/超时/非 2xx 都算失败，落 success=false 用量流水后抛 502。
- **API Key**：明文 `sk-llm-` + 32 字节 base64url，库中只存 sha256 hex；明文只在创建响应出现一次，列表接口绝不返回哈希。
- **金额/大整数**：费用用 `Prisma.Decimal`（Decimal(14,8)），跨 JSON 前 toNumber()；`monthlyTokenQuota` 是 BigInt，API 边界以字符串传输（main.ts 已注册 BigInt.toJSON）。
- **PG 事务内唯一冲突（P2002/25P02）不可 try/catch 重试**：slug 等用「先 SELECT 占用集合再挑选」法（见 auth.service createOrgWithUniqueSlug）。
- **审计**：写操作在同一事务 SAVEPOINT 内 `AuditService.record`；不能删除最后一个 ACTIVE OWNER。
- **守卫范式**：控制器 `@UseGuards(OrgContextGuard, PermissionsGuard)` + `@RequirePermissions('code')`；公开路由必须显式 `@Public()`（全局 JwtAuthGuard 默认拦截）。
- 权限点（菜单/按钮 perms）三处同步：`prisma/seed.ts` 菜单 → 后端注解 → 前端 `hasPerm('code')`。
- 前端遵循 React 封装范式（react-hook-form / zustand / 组件库 ui.tsx），不写命令式原生 DOM 操作。

## 交付要求

技术命令只从 package.json 脚本读取，禁止编造运行结果；改动后至少跑 `pnpm lint` 与 web `next build`。
供应商密钥、.env 不入仓库；新增供应商优先「字典 + 环境变量」配置化，而不是加代码分支。
