# Agent Workbench 生产部署与验收

**2026-10-13 更新：** 执行API和两个Worker为 `/opt/agent-workbench/releases/20261013-word1`，Console保持 `/opt/agent-workbench/releases/20261013-playground1`，办公初版office1作为历史基线。前端有 `/workbench`、`/office`、`/analytics`、`/calendar`，Playground默认DeepSeek已接通。部署使用 `compose.backend.yaml` 加 `compose.office.yaml`；只更新执行服务时使用 `--no-deps`，避免意外重建Console。Word新增设计／验收见 OFFICE_DATA_EXECUTION_DESIGN、WORD_R1_DELIVERY，其余见原实现／测试／手册。下面 2026-10-12 的记录保留为历史基线，不视为当前服务状态。

更新：2026-10-12，北京时间。公网登录、真实模型报告、独立账号审批和页面 JSON 导出已跑通；尚未完成全部工业级发布门槛。

## 当前部署

- 前端：Vercel purelamp / agent-workbench-20261011，https://agent.purelamp.uk/agents 。
- 后端：弗吉尼亚 Ubuntu 24.04，170.106.161.82，2 核 / 4GB / 60GB。部署目录 `/opt/agent-workbench/releases/20261012-va1`。
- API：https://api-agent.purelamp.uk ，Cloudflare A 记录仅 DNS 指向上述新 IP；前端 CNAME 仍指向 Vercel，portfolio 根域名配置未修改。
- Caddy 系统服务负责 HTTPS 与自动证书管理，代理 `/api/v1/*` 到本机 3161。云防火墙增加 TCP 80/443；数据库、Redis、Execution API 和 Worker 不发布公网端口。
- Docker 部署 NestJS Console API、FastAPI Execution API、PostgreSQL 17、Redis 与两个 Worker。管理员迁移角色与运行角色分离，执行表 FORCE RLS，检查点独立 schema。
- 私有服务器配置 `/opt/agent-workbench/shared/.env.production`（600），模型/数据库/JWT 密钥不进入源码或 Vercel 前端环境。

南京 175.27.244.98 的旧部署和其他应用保留。它是迁移前副本，没有双向数据库复制；当前公网写入入口是弗吉尼亚。另一台 Windows 轻量服务器没有参与本次部署。

## 登录与使用

生产管理员：owner@agent.purelamp.uk；审批者：reviewer@agent.purelamp.uk。密码保存在本机不归档的 `production-login.local.txt`，不是开发密码 12345678。

管理员在 `/agents` 创建调研问题，选择已配置模型方案，填写证据标题、正文和可选来源 URL。等待规划、检索工具、撰写、评审完成后进入人工审批。换审批账号核对报告与引用，再批准或拒绝；创建者不能自批。批准后可以导出 JSON。

当前只有 DeepSeek 默认方案完成真实验收。Qwen、ChatGLM、自定义供应商已预留配置但没有真实 key；Tavily 搜索未配置，界面明确使用提供的资料。证据 URL 是来源标签，不进行任意网页抓取。生产邮件未配置，因此注册和邮件找回入口关闭。

## 已通过的验收

1. 迁移前账号、已审批报告、模型账本与检查点恢复到新服务器；原 2 个生产账号保留。
2. 新服务器内部真实模型与独立审批通过，运行 0277e8a5-2f13-4be9-b245-2a81d5775d6f。
3. 通过实际公网页面登录管理员，创建四证据调研任务，真实 DeepSeek 四角色调用成功；再登录独立审批者批准，任务 completed，并通过页面导出 JSON。
4. 公网报告运行：9a3f6b13-4938-4ece-95f2-fc50f2c9e833。4 次模型调用，计入 8,107 tokens，配置费率估算 0.004290 USD；最终账单仍以供应商为准。
5. 17 项实际公网 API 检查通过：健康代理、未登录拒绝、错误密码拒绝、两账号登录、安全 HttpOnly/Strict Cookie、Cookie 身份、真实 PostgreSQL 模式、非成员组织拒绝、无 Origin 修改拒绝、报告完成与引用检查、审批账号身份不同且不能创建任务、退出与旧 JWT 撤销。
6. 新服务器备份恢复到独立临时数据库通过。每日备份 timer 已启用，02:30 UTC（北京时间 10:30）并随机延迟最多 10 分钟。首次自动定时触发尚未验收。
7. 新服务器公网正在使用 Caddy 自动签发的新证书，证书校验启用；迁移使用的旧证书副本已清理。
8. 源码此前 27 项 Python 回归、2 项真实 PostgreSQL 隔离/恢复/双 Worker 测试、API 类型检查、前端 lint 与 Linux 生产构建通过。此次迁移没有更改业务代码。

独立账号审批是端到端流程测试，不代表另一位真实业务人员已经审核，也不执行外部发布/下单。模型报告仍需人工校核；本次报告局限项存在措辞不够准确的问题：E4 已提供当前服务器规格，不能笼统表述成完全没有规格证据。原始模型输出保留供评估，不作为商业扩容决策结论。

## 运维

```sh
cd /opt/agent-workbench/releases/20261012-va1
docker compose --env-file /opt/agent-workbench/shared/.env.production -f compose.backend.yaml ps
docker compose --env-file /opt/agent-workbench/shared/.env.production -f compose.backend.yaml logs --tail 80 execution-api worker console-api
python3 scripts/backup-database.py
python3 scripts/backup-database.py --verify
systemctl status caddy agent-workbench-backup.timer
```

不可输出展开密钥的 compose config；升级前先备份，不运行开发演示 seed。源码 `Caddyfile.backend` 是 API 站点模板，已有 Caddy 配置时只合并该站点，不覆盖其他站点；验证配置后再 reload。

后端构建使用锁定依赖。在海外服务器构建可使用 `docker compose ... build --build-arg PIP_INDEX_URL=https://pypi.org/simple` 覆盖国内镜像。构建/迁移/启动需顺序执行；迁移持有管理员凭据，应用使用最小权限角色。

备份在服务器私有 shared/backups 中，包含账户哈希和报告，不可公开下载。工具不删除历史备份，需安排留存策略。单磁盘备份不等于异地灾备；恢复到另一台机器前需初始化相应数据库角色并安全提供私有配置。

## 后续发布门槛

公网核心闭环已验收。生产邮件/SSO、联网搜索真实供应商、模型语义质量冻结评测、集中告警、压测、进程崩溃注入、异地备份与留存删除、明确 RTO/RPO 仍待完成。当前只有单台生产后端，未实现跨机高可用。

长期记忆、GitHub PR 发布、运营外部动作和自动下单尚未实现。执行事件是排错审计记录，不是不可篡改审计；引用 ID 正确不等于证据支持每个结论。原始需求与派生范围保留在 ORIGINAL_REQUIREMENTS.zh-CN.md 和 PRODUCT.zh-CN.md。
