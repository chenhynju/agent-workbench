# 数据分析与数据版本：接口验收报告

日期：2026-10-26，北京时间。范围为当前代码定义的23个相关HTTP路由，通过生产Console API进行实际调用，并补本地隔离回归。不是浏览器或Office视觉验收，不宣称每个业务分支均已穷举。未部署代码、修改生产schema/角色/密钥或触发物理删除。

## 结论

**现网115项断言：103通过、12失败。失败归为3组问题，并非12个独立bug。** 主分析链路和数据版本/字典保存可用；现网治理用途执行和留存接口未通过，不能宣布数据治理验收通过。

验收脚本：[verify-data-interfaces-live.py](../scripts/verify-data-interfaces-live.py)。原始结构化证据在`.test-runs/data-api-20261026-038236ba66/results.json`。不在源码中存储密码、JWT或签名票据；脚本读取既有本地凭据，密码不打印。生产任务和治理只操作本次新建的合成数据，未读取其他业务文件内容、改变组织权限或登出用户的其他浏览器会话。

### 真实纵向链路

- 两份全新合成CSV：6输入行，含前导零、重复id及非法金额；新建规划任务`90728cb6-ee55-4251-a8b2-ff1fb6d80c4a`。
- 实际模型方案生成、未确认不产物、相同幂等返回同任务、冲突幂等409、仅修改方案标题的修订、旧revision/hash拒绝、最新确认及重复确认通过。没有以手写方案替代模型输出。
- 实际清洗完成：4结果行，id为001/002/003/004，A=30.15、B=8.75、合计38.90；机器数据保留原值和源行标识。独立按v1 JSON序列化重算行hash，与manifest一致，不从转义CSV逆推数据。
- `report.xlsx`、`dataset.json`、`cleaned.csv`、`processing-log.json`四件套真实生成并下载，逐件SHA256核对。Excel读取确认原生图表与前导零；不冒称本轮MS Office/WPS视觉通过。
- 新数据版本`571f03d7-f6ca-4542-9119-9f6095888370`，按run过滤恰好1项；详情verified，schema/profile及dataset_ref可读，顶层不返回raw rows/samples；分页无重复。
- 字典发布/修订与期限精确保存通过，未知字段、过期期限、结构不匹配、重复用途、旧revision均拒绝。用途探针结束后恢复为`view + export_raw`及原30天期限，读取核验与探针前完全一致。
- 创建另一个独立合成通用分析任务，实际取消达到cancelled；取消后确认被拒绝。未取消任何历史任务。
- 完成的规划/清洗任务账本为2878 tokens、1358 micro-USD配置费率估算；不是供应商最终账单，也不包含取消任务可能产生的费用。

## 问题清单与复现

### P1-01：已保存的治理用途未约束生产读取和下载

只在上述新合成版本复现。复现步骤：

1. `GET /datasets/{id}/governance`读取当前revision和dictionary。
2. CAS发布`allowed_purposes=["view"]`，接口201，随后旧revision发布正确返回409，证明治理版本已生效保存。
3. 分别请求`GET /workbench/artifacts/{id}`下载report.xlsx、dataset.json、cleaned.csv；再申请dataset.json下载票据访问direct-download。
4. **全部仍返回200**，JSON/CSV和签名直链返回内容的SHA256与原件一致；期望为用途拒绝的4xx。
5. 再CAS发布`allowed_purposes=["export_raw"]`，请求`GET /datasets/{id}`仍200/verified，`GET /workbench/tasks/{run}`仍200返回来源任务结果；期望版本阻断且不暴露schema/profile、来源任务拒绝读取。
6. finally恢复原字典，GET核验完全一致，未留下人为限制。

6个失败断言归此组（首次report.xlsx探针1项、JSON/CSV/签名下载3项、view2项）。影响是业务用途限制失效；本轮没有证明匿名访问或跨租户越权，不扩大表述。当前本地`api.py`中的`enforce_run_access/enforce_run_download`应执行此约束，现网行为与源码不符；需核对部署版本和执行服务接线，不能只凭代码存在就称生产已修复。

### P2-01：现网留存策略接口不可用

上述存在且可读取的新版本，已登录情况下GET/POST `/datasets/{id}/retention`均返回404；POST仅使用`remove_originals=false, backup_scope=external_pending`的非破坏性策略。匿名对应两种方法也404，共4个失败断言。当前本地Nest/Python均定义这两个路由；需核对生产Console模块与执行服务版本，属于部署/功能缺口。404不证明认证绕过，也不能证明生产定时清理已启用或停用。

### P2-02：签名票据重放被拒绝，却返回502

同一票据首次上传/下载成功，第二次使用同票据均502，共2个失败断言。未发生成功重复上传/下载，不能称重放保护失效；问题是把可预期的已消费授权错误表现为网关故障，可能误导客户端重试及运维告警。本地AgentsService把执行服务401转换成502，与观察一致；最终根因仍需服务日志确认。不要为修正状态码取消nonce/认证校验。

## 路由覆盖矩阵

以下均为生产域名`https://agent.purelamp.uk/api/v1`下的路由。PASS表示已列明分支通过，不自动扩大到全部输入、全部角色或全部文件格式。

| # | 方法 / 路由 | 本轮验证 / 结果 |
| --- | --- | --- |
| 1 | GET `/workbench/capabilities` | PASS：已登录能力读取 |
| 2 | GET `/workbench/usage/:month` | PASS：2026-10用量、匿名拒绝 |
| 3 | POST `/workbench/assets` | PASS：普通CSV上传、缺文件/匿名拒绝 |
| 4 | GET `/workbench/assets` | PASS：素材列表、匿名拒绝 |
| 5 | POST `/workbench/upload-ticket` | PASS：实际票据；非法digest/匿名拒绝 |
| 6 | POST `/workbench/direct-upload` | 首次成功、缺票据/内容不匹配拒绝；重放502 FAIL |
| 7 | POST `/workbench/download-ticket` | PASS：真实成果票据、非法artifact/匿名拒绝 |
| 8 | GET `/workbench/direct-download` | 内容SHA通过、无效票据拒绝；重放502及export_raw用途 FAIL |
| 9 | POST `/workbench/tasks` | PASS：通用分析创建、非法输入/匿名拒绝；此任务仅用于取消，不称通用工作流完整训练/分析通过 |
| 10 | GET `/workbench/tasks` | PASS：列表、匿名拒绝 |
| 11 | GET `/workbench/tasks/:id` | 实际规划/执行/取消轮询通过、伪造组织拒绝；view用途 FAIL |
| 12 | POST `/workbench/tasks/:id/cancel` | PASS：本次任务达到cancelled、不存在404、已完成任务409、匿名拒绝 |
| 13 | GET `/workbench/artifacts/:id` | 四件套SHA通过、不存在/匿名拒绝；export_raw用途 FAIL |
| 14 | POST `/workbench/data-plans` | PASS：真实规划、幂等/冲突、缺key/非法输入/匿名拒绝 |
| 15 | GET `/workbench/data-plans/:id` | PASS：实际方案读取、不存在/匿名拒绝 |
| 16 | POST `/workbench/data-plans/:id/revise` | PASS：标题修订、旧revision/已确认状态/未知字段/匿名拒绝 |
| 17 | POST `/workbench/data-plans/:id/confirm` | PASS：最新hash、重复确认；旧hash/revision/未知字段/已取消/匿名拒绝 |
| 18 | GET `/datasets` | PASS：列表、limit边界、UUID、run过滤、游标前进、匿名拒绝 |
| 19 | GET `/datasets/:id` | verified/hash/no raw rows通过，非法/不存在/伪造组织拒绝；view用途 FAIL |
| 20 | GET `/datasets/:id/governance` | PASS：字典/期限/revision精确读取、匿名拒绝 |
| 21 | POST `/datasets/:id/governance` | 保存/CAS/字段/期限/结构/重复用途/伪造组织/匿名校验通过；不能据此认为下游用途约束通过 |
| 22 | GET `/datasets/:id/retention` | FAIL：存在版本也404 |
| 23 | POST `/datasets/:id/retention` | FAIL：非破坏策略请求404 |

## 隔离环境验证与未覆盖边界

- 本次定向Python：**48 passed / 2 skipped，156.58秒**。包括分析清洗、版本hash/schema、治理/用途/过期、退役、调度与派生清理。两项PG用例未配置独立URL而跳过，不算通过。命令：
  `.venv/Scripts/python.exe -m pytest -q tests/test_data_pipeline.py tests/test_dataset_versions.py tests/test_dataset_governance.py tests/test_dataset_retention.py tests/test_retention_scheduler.py tests/test_retention_lifecycle.py --basetemp=.test-runs/data-api-local-20261026 --tb=short`
- 同日项目验收的独立PG/RLS/留存：**19 passed，416.96秒**，`project-audit-20261026/postgres-rls.log`，临时集群已正常关闭。此为独立PG补证，不将有重叠测试数量累加为唯一案例总数。
- Nest数据权限/签名复测：**5 passed**，含数据权限不继承agent:read、发布需manage、schema字段投影、查询与retention body签名。命令`pnpm --filter @llm-console/api run test:datasets`。供应链检查曾访问配置的镜像源；未修改生产配置。
- 脚本Ruff通过。仅新增验收脚本与文档，没有修复或部署生产问题。
- 没有在现网开启实际到期、物理清理、删除原件、篡改文件/manifest、创建低权限账号或改成员角色。到期/清理、跨tenant/SELF、低权限正交RBAC等使用隔离测试证据；生产本人账号伪造组织403，不等同于真实A/B账号全链验证。
- 本轮仅使用两份小CSV，不能推广到所有XLSX、GB18030、10MB/10万行极限、长期并发或浏览器操作。全产品页面覆盖仍未完成。

## 重跑

`python -u scripts/verify-data-interfaces-live.py`会新建合成素材及一次真实模型规划/清洗任务，并保留证据和测试数据，可能产生小额既有模型用量；不自动重试未知结果的POST。`--supplement <本次证据目录>`及`--purpose-probe <本次证据目录>`仅操作该目录记录的新合成任务/版本，追加结果；它们不是幂等的全量重跑命令，不应套用到客户历史版本。用途探针用finally恢复原策略，但网络中断仍需依照保存的版本/revision核对恢复；不要假设请求失败就没有生效。

优先处理P1治理执行缺口，再核对留存路由部署，最后调整重放错误分类；修复后需重跑上述生产合成链，不能用本地PASS替代生产复测。
