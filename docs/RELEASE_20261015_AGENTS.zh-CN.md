# 2026-10-15 代码归档与调研页发布

## 范围

全项目源码归档至私有 GitHub 仓库 `chenhynju/agent-workbench`；M0–M2 为当前开发快照，仍存在未验收项，不宣称全部完成。

生产前端从 20261014 注册发布快照增量更新，仅替换 `/agents` 页面。增加四步指南、问题示例、资料规则、状态下一步、权限与审批说明、JSON 导出标注。后端、数据库、密钥、权限和生产训练配置没有变化。

## 验证与发布

- `console` 中 `pnpm lint`：Nest 类型检查及 Next lint 通过。
- `scripts/verify-next-isolated.ps1`：隔离 Next 构建通过，证据 `.test-runs/ml-web-build-37c5a1286dab488aa74ff4f9b1f3f4cd/build.log`。
- Vercel 云端编译、类型检查及 27 页面生成通过。
- 新部署 `dpl_FxdYYJynrjP2xmuVQtR2SLELdTWx`，READY，正式别名 `https://agent.purelamp.uk`。
- 原部署 `dpl_2pvSFNKkn5jwU12HkLKWTzj4iHD7` 保留，可用于前端回退。
- 正式域名 `/login`、`/agents` HTTP 200；后端 `/api/v1/health/ready` HTTP 200，数据库、Redis up。
- `python scripts/verify-agents-published.py`：正式域名实际提供的 agents JS 含四步指南、开始调研、JSON 导出和客户反馈示例，四项断言通过。

HTTP 状态和构建不能替代登录后业务验收。本次没有新建线上调研、消耗模型调用或重新执行双人审批；这些没有记为本次 PASS。

## 归档

`scripts/archive-source.py` 以源码白名单生成 tar.gz、逐文件 SHA-256 清单和归档哈希。排除实际环境变量、私有本地配置、账号密码、数据库、运行数据、测试运行目录、依赖与日志。原始客户数据不进入 Git。

私有仓库已创建，`main` 首次提交 `cd94143` 已推送。密钥扫描仅命中 seed.ts 中的三个 DEMO_KEYS（开发演示 Token），全部含 demo、前缀为 sk-llm-，不出现在实际环境/服务器登录/生产登录私有配置中；自动审批复核后允许推送。
