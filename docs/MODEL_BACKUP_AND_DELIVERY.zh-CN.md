# 模型备选、工业化交付与客户付费评估

更新：2026-10-13。建议和待验证假设不是市场统计、报价或模型质量保证。

## 1. 当前模型与备选

默认DeepSeek已完成真实Office、数据、PDF、纪要和VBA源码任务；本地已有key无需再次申请默认模型。当前新工作台选择器应至少显示可用默认方案，其他缺配置项禁用。备用key留空不会阻止默认功能。

建议先增加两个独立供应商：
- Qwen：作为中文文档、结构化输出及工具计划的候选备份，利用现有qwen配置槽。
- Gemini：作为长材料/多模态方向的候选，利用custom兼容槽；当前应用只是文本计划，填key不会自动获得OCR或PDF视觉能力。
- 可选GLM：偏代码/VBA需求再评估，使用chatglm配置槽。必须使用普通按量API产品和对应endpoint，不能假设订阅套餐key通用。

推荐顺序：DeepSeek默认→Qwen→Gemini；不是同时买很多key。选当前账号能用的模型ID，每个运行同一冻结任务集，比较完成率、数字/引用、费用、时延、隐私和地域。

Qwen官方支持兼容Chat Completions，key与endpoint地域必须一致；某些地区使用workspace专属域名，不能直接照抄旧dashscope地址。

## 2. 配置项（不要将真实值写在文档）

根本地.env及服务器 /opt/agent-workbench/shared/.env.production：

```dotenv
# 已有默认DeepSeek；保持当前真实可用配置
MODEL_PROVIDER=default
MODEL_KEY=__已有私有配置，不在文档复制__
MODEL_URL=__完整HTTPS chat/completions地址__
MODEL_NAME=__账号可用模型ID__
MODEL_INPUT_USD_PER_MILLION=__官方输入价，美元每百万token__
MODEL_OUTPUT_USD_PER_MILLION=__官方输出价，美元每百万token__

# Qwen候选
QWEN_API_KEY=
QWEN_MODEL_URL=
QWEN_MODEL_NAME=
QWEN_MODEL_THINKING=
QWEN_INPUT_USD_PER_MILLION=
QWEN_OUTPUT_USD_PER_MILLION=

# GLM候选
CHATGLM_API_KEY=
CHATGLM_MODEL_URL=
CHATGLM_MODEL_NAME=
CHATGLM_MODEL_THINKING=
CHATGLM_INPUT_USD_PER_MILLION=
CHATGLM_OUTPUT_USD_PER_MILLION=

# Gemini或其他兼容供应商候选，只能代表一个custom方案
CUSTOM_API_KEY=
CUSTOM_MODEL_URL=https://generativelanguage.googleapis.com/v1beta/openai/chat/completions
CUSTOM_MODEL_NAME=__选择当前账号可用且支持所需JSON输出的模型ID__
CUSTOM_MODEL_THINKING=
CUSTOM_INPUT_USD_PER_MILLION=
CUSTOM_OUTPUT_USD_PER_MILLION=
```

把所有endpoint的实际hostname加入MODEL_ALLOWED_HOSTS，逗号分隔，保留已有host。Qwen URL填写控制台所示完整HTTP endpoint，包含/chat/completions；key与地域/workspace匹配。思考参数不要复制DeepSeek专用字段到不兼容供应商，留空后做实际协议测试。

价格未知时不填0假装免费；按实际适用价配置，账单仍以供应商为准。变量填完还需要重新部署API/Worker，并完成实际调用，不是只见configured就称验收通过。

官方文档：
- https://www.alibabacloud.com/help/en/model-studio/compatibility-of-openai-with-dashscope
- https://www.alibabacloud.com/help/en/model-studio/get-api-key
- https://ai.google.dev/gemini-api/docs/openai
- https://ai.google.dev/gemini-api/docs/api-key
- https://docs.bigmodel.cn/ （GLM产品/普通API凭据与当前文档需实际控制台核对）

## 3. 切换与失败策略

当前手工在新任务选择可用方案，固定模型快照；修改任务可沿用原选择。不会在unknown结果时自动换供应商重复收费，也不会默默把敏感材料发送到新供应商。

工业化需要：按组织允许供应商、字段最小化、明确跨境/供应商发送规则、协议适配、冻结质量评测、限流/超时与熔断、价格版本和预算。自动failover是单独能力，不能因有两个key便宣称高可用。

## 4. 工业级判断

结论：当前是可部署、具有真实交付链路的受控试点版本，不是已完成全部工业级门槛的通用Agent平台。

| 维度 | 当前证据 | 商用前门槛 |
| --- | --- | --- |
| 功能 | 真实模型生成Office/PDF/纪要/VBA源码；真实pandas计算及文件下载 | 客户真实任务、多格式/版本兼容、完整修订 |
| 正确性 | 合成指标参考值、公式300、图表彩色形状检查 | 冻结业务样本、独立评审、全页视觉QA、真实Office和宏测试 |
| 身份隔离 | 登录、权限、短期签名、nonce、RLS、文件hash | 扩大攻击覆盖、组织资源政策、定期安全审查 |
| 执行 | 双Worker、心跳、PG锁、计划缓存 | job级强隔离、完整fencing、取消子进程树、阶段恢复和崩溃注入 |
| 外部动作 | Google加密连接、确认、固定事件ID、unknown对账 | 实际账号授权验收、后台outbox、自动对账、更多变更场景 |
| 容量 | 单台2核/4GB，另有应用，当前任务已跑通 | 约定负载、队列/延迟/成功率、CPU/内存压测，必要时分执行节点 |
| 运维 | 部署前数据库备份恢复通过 | 文件与密钥的异地备份、恢复演练、留存删除、告警值班与SLO |
| 成本 | 每任务模型预留/结算 | 搜索/执行/存储统一账本，客户配额与供应商发票核对 |
| 产品 | 有成果与操作页面 | 3–5目标用户重复使用，测真实复核/返工时间 |

不能以“多Agent”“LangGraph”“几十个功能点”替代这些证据。VBA源代码不执行、任意Python不开启是明确边界，不能把未实现能力改名成安全性已证明。

## 5. 潜在客户会不会付钱

存在值得验证的客户场景，但目前没有客户访谈、付费订单或续费证据，不能断言有人愿意为此付费。

泛用“帮你写PPT/画图”很容易与现成办公助手竞争。较有价值的是重复业务流程与既有资源集成：
- 多门店运营：固定数据字段/口径、每周销售表→品牌Excel/PPT→经理复核。
- 咨询/项目团队：项目材料→统一版式简报、汇报、会议纪要与行动项。
- 小型工程团队：执行/测试记录→项目验收与例会资料，保留输入/结果版本。

付费对象是减少重复劳动和返工的交付服务，包括模板定制、数据映射、权限、上线、培训与维护。固定模板和口径、可重复验证，比无限泛化承诺更适合首个客户。

验证流程：找3–5位同一类型用户→使用他们已授权的真实材料完成至少10次同类任务→记录人工基线、等待、复核、修改和成果接受率→提出清楚范围的付费试点→观察是否购买、重复使用与续费。免费夸奖不能等同付费需求。

报价需考虑模型、机器、存储、失败重试、人工检查、定制和支持时间，不只看Token账单。最终合成五任务配置费率估算0.008945美元，只是模型用量示例，不能用于承诺完整服务价格或利润。

## 6. Vercel与腾讯云备选

当前Vercel页面可发布。文件用签名直传后端，不需要仅因上传限制迁移整个前端。

备选：Next.js frontend容器→127.0.0.1:3170；Nginx→127.0.0.1:3171；现有Caddy保留80/443与TLS并代理该内部端口。API继续3161。不能直接让新Nginx抢占现有Caddy公网端口。

配置已提供：compose.frontend-fallback.yaml、deploy/nginx-office-fallback.conf、deploy/Caddyfile.frontend-fallback。当前不安装/启动Nginx、不改agent域名DNS；触发条件是实际Vercel可用性/容量/成本不满足约定目标。

启用步骤：备份当前配置→在专用构建环境生成frontend镜像→验证Next容器→安装并只启用内部Nginx站点、nginx -t→验证两层代理/API/上传/下载/callback→确认服务器资源足够→仅切agent.purelamp.uk DNS→加入Caddy前端站点、validate/reload→公网验证→保留Vercel回退路径。

这份备选没有在生产启用，也没有负载验收。把前端搬到同一台小服务器不会自动增加整体容量，还会共用后端故障域。
