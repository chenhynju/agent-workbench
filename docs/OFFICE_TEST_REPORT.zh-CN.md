# 办公与分析工作台测试报告

日期：2026-10-13。记录本次实际运行；未通过/未运行项单列，不把部署或结构检查等同工业级质量。

2026-10-14追加：本文保留历史批次。最新后端20261014-office1、Excel R2/三条PPT真实模型闭环、文件选择与导航、26项专项和4项隔离PG、双环境未通过项、Google网络阻塞详见[本轮交付报告](OFFICE_COMPLETION_REPORT.zh-CN.md)。下列旧测试数量不代表本轮总量。

## 1. 环境与部署

- 本地Windows/Python3.12、Node22；生产Ubuntu24.04、PG17、Node22容器、Python3.12、LibreOffice、Noto CJK。
- 前端Vercel，https://agent.purelamp.uk/workbench；后端release /opt/agent-workbench/releases/20261013-office1。
- 最终前端已部署Ready，agent.purelamp.uk别名保持；后台API健康、两个Worker运行。其他docsage容器运行状态未中断。
- 更新前与更新后数据库备份均在独立临时数据库恢复成功。新增Prisma日历迁移及执行表RLS已部署。

## 2. 自动测试

| 测试 | 实际结果 | 覆盖与限制 |
| --- | --- | --- |
| Python全套 | 45 passed，3 skipped | 原报告、桥接/重放、模型账本、搜索、监控及新Office/分析；3个PG测试在本地无配置而跳过 |
| 独立PostgreSQL | 3 passed | 新建office_validation_*_test，迁移后测真实RLS、重启恢复/双Worker和列受限monitor；结束清理临时库，未用业务库做测试目标 |
| 原API回归 | 5 passed | 历史消息、A/B/A请求失效、权限、超时、错误体脱敏 |
| 新日历/文件ticket | 6 passed | AES-GCM、浏览器state绑定、确认/参数冲突、unknown不重复创建、文件内容绑定、用途隔离与过期 |
| lint/typecheck/build | 通过 | Python Ruff、API tsc、Next lint/production build；并有Vercel实际构建Ready |

新Python六案例：上传/幂等/成果下载/跨租户、无效文件与危险公式、真实统计与非空彩色图、源Word副本编辑、PDF书签/扫描件检测、VBA只生成源码。

命令：
```powershell
.venv/Scripts/python.exe -m pytest -q --basetemp data/pytest-release-final --tb=short
.venv/Scripts/python.exe -m ruff check app tests/test_workbench.py
```
在console目录运行：pnpm lint、pnpm build、pnpm test、pnpm --filter @llm-console/api run test:calendar。

## 3. 真实模型合成任务验收

使用已授权的生产账号与DeepSeek，仅发送本次合成资料，不读取已有私有报告。

| 场景 | 最终运行ID | 验收证据 |
| --- | --- | --- |
| Word/Excel/PPT | 03576c1b-fe4d-461f-b9a3-80cb9a6e7c0a | 原生三文件、对应PDF；预算表100/200/SUM缓存300已读取核对 |
| pandas/NumPy/绘图 | 21100d10-a055-42b7-b98c-475d64254d5f | A=30、B=10；真实柱状图视觉检查；Excel有分析结果和可视化Sheet；CSV/代码/metrics交付 |
| PDF摘要 | 347ac1fa-d137-49a7-9149-bd495bce0149 | Word、Markdown、PDF提取JSON；包含页码/目录处理；只验收一页合成文本PDF |
| 会议纪要 | b681949b-7342-4a56-aca0-74d9fc665d20 | Word/PDF/Markdown，缺失时间、职务等标待确认 |
| VBA | f406eee9-dd86-4361-b715-d01f530a7a09 | bas、说明、测试示例；未执行/编译，不作为宏正确性通过证据 |

本轮五任务模型账本合计13,212 tokens，配置费率估算0.008945美元；不是供应商发票，也不含机器、存储、人工复核与支持。

本机证据 data/live-office-acceptance/<运行ID>/acceptance.json 及实际文件；不作为可公开发布客户数据的目录。报告合成数据示例可供审阅。

## 4. 文件传输验收

scripts/verify-file-transfer-live.py：5,460,015字节CSV、70,000行直传成功；上传同ticket重放被拒绝；直接下载与记录SHA-256一致；重复下载ticket被拒绝。文件经api-agent直传/下载，Vercel只处理小型ticket与控制请求。

浏览器已验证新工作台任务列表、真实指标表、成果获取及图表预览。日历页面有已配置OAuth入口；真实账号尚未授权，因此不将会议创建标通过。

## 5. 发现并修复的问题

1. Vercel原项目输出目录仍按public解释：增加nextjs/.next发布配置后Ready。
2. Windows测试临时目录受限：使用项目内隔离目录及正常权限运行；并非业务代码测试通过的替代。
3. PDF/纪要被可选风格问题阻塞：限制提问为必需信息，已有材料直接交付。
4. XlsxWriter公式缓存0且LibreOffice默认不重算：置空缓存触发重算，再验证SUM实际300。
5. 模型给sum_revenue别名而结果列为revenue：映射到实际列，不静默输出表格图片，新增真实彩色图检查。
6. 旧Caddy API限额及Vercel代理限制：专用签名上传12MB路由、后端10MB文件限额、一次性直传/下载。
7. Workbench账本stage与模型路由stage不一致：分离routing_stage=planner，保持任务模型快照。

修复前2ca1b368...预算缓存0、1d6e55c9...图表为表格图片的合成文件保留，其validation已明确改为历史验收未通过，不冒充通过证据。修复前PDF waiting_input样本保留。

## 6. 未验收与交付门槛

- Google真实授权、忙闲/事件创建/撤销：待用户授权后的实际测试。
- Microsoft Office/VBA编译运行、复杂模板无损、全页视觉QA：未验收。
- 扫描PDF OCR、音频转写、多表Join、任意Python、外部Skill市场：当前未实现。
- 長PDF全文：提取/模型节选限额明确，不能称完整全文分析。
- 目标负载/SLO、强沙箱、安全攻防覆盖、跨机高可用、文件异地备份/留存删除：未完成。
- Next.js+Nginx腾讯云备选：配置已准备，未启用、未负载验收；当前未切DNS。
- Qwen/Gemini/GLM：仅配置/接入建议，未提供可用key并实际调用，不计成功模型。

因此交付结论是“功能上线且核心合成链路通过，可进入受控试点”，不是“全部工业级验收已完成”。

## 7. 收尾只读复核

2026-10-13重新登录生产测试账号：工作台页面、能力接口、Agent月度用量接口和日历状态接口均返回200。两个Worker持续运行，执行API及数据库健康；同机docsage服务健康。

当月Agent账本29次调用、59,135 tokens，配置费率估算0.035654美元，uncertain_calls=0；这包含开发验收中的多次调用，不代表上表五个最终任务的费用，也不代表供应商发票。Google状态仍为configured=true、connected=false，真实账号预约验收继续待完成。

本次服务器只读检查：根磁盘剩余约16GB，内存available约2.3GB，Swap已有约1GB使用。未运行容量压测；启用同机Next.js备选前需核对资源、构建峰值和约定并发。
