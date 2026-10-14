# Agent Workbench：产品需求与工业化验收

本文件为原始需求的派生设计。目标用户是研究分析员、工程负责人、运营人员和审批者。核心交付物是可以追溯证据、审批与执行历史的结果，而不是多角色聊天记录。

## 范围与顺序

| 优先级 | 用户场景 | 输入 → 输出 | 验收 |
| --- | --- | --- | --- |
| P0 | 竞品/技术调研 | 问题、证据 → 结构化报告 | 引用 ID 有效；审批前不可释放；暂停重启可恢复 |
| P0 | 运行管理 | 创建、查看、拒绝、取消、重试 | 幂等；状态转换有效；拒绝有独立终态；有事件记录 |
| P0 | 工程验证 | 演示、真实模型模式 | 明确区分；演示不冒充 AI；真实模型需要独立集成评测 |
| P1 | 自动网络检索 | 查询 → 有时间与 URL 的证据 | 固定检索供应商；超时、限流、恶意内容隔离；禁止任意 URL |
| P1 | PR 审查 | 仓库、PR、提交 SHA → 行级发现草稿 | 最小权限 GitHub App；校验 SHA；代码是非可信数据；发布前审批 |
| P1 | 运营自动化 | 批准的目标与工具 → 可核对执行回执 | 审批绑定动作参数哈希、过期时间；幂等键；未知结果需对账 |
| P2 | 招聘辅助 | 经授权的简历与岗位 → 证据化匹配建议 | 数据留存、删除、偏差评测与人工决定；不自动淘汰候选人 |
| P2 | 投资资料整理 | 合法来源材料 → 风险/假设与证据清单 | 时点、来源、冲突披露；不自动交易 |

第一版本实现 P0 本地单组织闭环。P1/P2 是已定义但尚未实现的产品范围。自动下单是外部副作用，必须等审批、幂等、对账都通过后才开放。

第二阶段新增 `console/` 全栈控制台，接入原 LLM Console 的登录、组织与权限。详见 `FULLSTACK.md`：团队 RBAC、SELF 访问范围、独立审批、报告版本绑定、短期内部签名与防重放已实现；执行库已迁移 PostgreSQL；当前交付与待完成门槛见 PRODUCTION.md。

## 工业级发布门槛（不能用脚手架通过代替）

1. 身份：OIDC/SSO；组织与成员；研究者、审批者、管理员；审批者与申请者分离；后端权限检查；服务账户轮换。
2. 数据：PostgreSQL、Alembic 迁移、RLS、备份恢复演练、留存删除；业务执行表与 LangGraph checkpoints 分离。
3. 执行：多 Worker 租约、心跳、fencing token；崩溃恢复；协作取消；有界步骤/工具/成本预算；死信队列。
4. 外部动作：transactional outbox；动作参数哈希审批；结果未知状态；幂等与对账。Checkpoint 本身不能保证副作用只执行一次。
5. 工具：注册表、JSON Schema、最小权限、网络出口 allowlist、大小限制、速率控制；MCP 连接身份不等于业务授权。
6. 模型：按组织与运行版本固定模型/提示词；usage ledger、额度预留与结算；供应商超时、429/5xx 有界退避；模型输出验证。
7. 可观测：trace_id、run_id、step_id、模型/tool span、队列年龄、耗时、错误率、token/成本；日志脱敏；告警与值班手册。
8. 评估：证据支持、引用有效、任务成功、拒答、注入攻击、恢复、审批绕过；每次模型/提示词更改跑冻结评测集。
9. 部署：锁定依赖、漏洞扫描、CI、staging、负载与故障测试；目标可用性与 RTO/RPO 由实际压测/演练确定。

## 已实现与边界

FastAPI、双 Worker、LangGraph PostgreSQL 检查点、执行表 FORCE RLS、本地证据工具、结构化输出、四角色真实模型调用、有界评审返工与瞬态重试、人工中断/恢复、幂等任务创建、任务事件和 React 团队工作台。

规划与评审在 demo 模式是确定性节点；live 模式各自调用模型。检索角色使用 chat/completions function calling 选择证据 ID，工具名白名单、参数结构与可访问 ID 都在服务端校验；限制单次调用。输入证据的 URL 仅作标签，不进行网络抓取。可选 Tavily 网络搜索、模型预算预留/结算和多 Worker 已实现；联网搜索没有配置真实 key，尚未完成供应商验收。长期记忆、PR 发布、下单与外部动作对账尚未实现。

## 状态与异常

queued → running → awaiting_approval → resume → running → completed / rejected。
执行失败 → failed → retry；queued/awaiting_approval/failed 可以取消。运行中的供应商请求不会被强制终止。

无凭证 401；其他组织任务 404；非法转换或幂等冲突 409；输入错误 422；队列满 429。仅重试 ConnectionError，不重试鉴权与业务错误；校验失败保存错误类型供检查。

## 技术决策

Python 3.12 + FastAPI + Pydantic + LangGraph。LangGraph 的显式节点、条件边、持久化、interrupt/resume 满足可审计执行需求；不同时引入 CrewAI，避免双重编排。轻量静态 Web 先验证产品闭环；团队工作台可再升级 React/TypeScript。SQLite 只支撑单机单 Worker；正式团队服务目标 PostgreSQL，不把 SQLite 描述成分布式平台。

官方依据：
- https://docs.langchain.com/oss/python/langgraph/persistence
- https://docs.langchain.com/oss/python/langgraph/interrupts
- https://www.langchain.com/oss-overview

这些文档支持框架能力选择，不能证明市场高溢价或本系统已经达到生产可用。
