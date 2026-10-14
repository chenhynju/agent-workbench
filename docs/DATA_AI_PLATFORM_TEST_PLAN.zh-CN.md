# 数据与AI平台：测试与验收规格

日期2026-10-13，版本2.0。状态：测试设计，以下用例全部NOT_RUN；没有把设计评审当运行通过。结合[旧ML-01至ML-18、TOR-01至TOR-06](ML_IMPLEMENTATION_HANDOFF.zh-CN.md#17-测试数据用例与可验证成功标志)执行，本文件增加平台、算法覆盖、存档和Agent用例。

## 1. 测试环境、数据与证据

使用独立开发/测试PG与应用最小权限角色，两个组织A/B，同组织创建者/其他成员/审阅者/管理员；管理员中止与数据读取权分开。使用独立合格CPU pool，GPU专项单独profile；不连生产数据，不覆盖Office Worker，不运行破坏性seed。浏览器记录真实账号/org与前后端版本；SQLite通过不能替代PG RLS。

固定数据集规格（生成器待实现，数据随阶段提交）：

| fixture | 固定输入与用途 |
| --- | --- |
| F1 regression | seed=42，600行；数值/类别特征、线性目标、少量缺失；原始CSV/XLSX等价值与ID前导零 |
| F2 classification | seed=42，1000行，正类20%；二/多分类变体；未知类别/单类/稀有类/缺标签另建版本 |
| F3 temporal-group | seed=42，200客户×12月，30天标签窗口；未来字段、实体重复与边界行；部分组合故意不可划分 |
| F4 adversarial | inf/全空/重复列与row_id/高基数；恶意单元格指令、路径穿越、symlink、超限压缩文件、hash篡改 |
| F5 exploration | seed=42，600行三簇、已知噪声；无标签版本及仅供测试的隐藏真值 |
| F6 domain | 小图像分类/分割manifest、合成序列、受许可短文本、用户物品交互、图节点/边、固定仿真环境 |
| F7 knowledge | A/B各30份版本化字典；50个调优查询+独立50个holdout；包含撤销/删除/冲突/注入文档 |

manifest记录生成器代码hash、seed、库版本、文件sha、逻辑hash、schema、预期row_id和许可。golden数值由独立参考实现/人工核对冻结，不从被测API输出反抄；真实LLM用固定提示版本与多次运行，不能用mock证明真实角色调用成功。

每次测试记录：case_id、requirement_id、算法/template ID、fixture/hash、版本/镜像/profile、环境、开始结束时间、实际步骤/响应、断言、artifact/hash、脱敏日志或截图、PASS/FAIL/BLOCKED/NOT_RUN及原因。API 200、截图菜单或依赖安装均不算功能通过。未提供pool/Office/GPU等环境标BLOCKED，不转成PASS。

## 2. 联动、治理与存档用例

| ID/需求 | 操作步骤 | 必须断言/证据 |
| --- | --- | --- |
| P-01 PLAT-01 | A上传F1→清洗确认→完成→用于ML→选择版本→创建实验 | 原件/清洗/plan/split ID与hash贯通；机器ID不丢前导零；Office状态与ML适用性分别显示；浏览器全流程 |
| P-02 PLAT-01 | 完成F1实验→预测新版本→生成Excel/Word/PPT→点击来源→预测再分析 | 所有报告数值对应冻结results；来源链完整；预测非真实标签；报告失败母实验仍completed；Office另做双环境验收 |
| G-01 GOV-01 | 发布字段字典v1→生成计划→改单位发布v2→确认旧计划 | 旧确认409/失效；历史字典可读；未经授权发布403；新计划绑定v2 |
| G-02 GOV-01 | F4运行非空/范围/唯一质量规则→查看命中→接受清洗建议 | 计数/row_id正确；block与warning不同；不自动删数据；接受后生成新版本，原件保持hash |
| G-03 GOV-01 | B猜A的dataset/model/artifact/lineage ID；A普通成员读self不可见资源 | API不可见；真实PG应用角色也拒绝；血缘不能侧漏字段或原件；缓存无跨组织命中 |
| G-04 GOV-01 | 活动实验时令来源到期/删除→尝试新训练/预测/下载→检查清理任务 | 新用途拒绝、活动job回收；原件/模型/预测/索引/cache清理可追溯；备份清理周期明确；审计脱敏留存 |
| R-01 ARC-01 | 完成F1含人工修订实验→申请完整授权包→解包校验 | 原始CSV/XLSX全部存在、sha相同；清洗/实际源码/配置/操作步骤/环境/模型齐全；无密钥绝对路径 |
| R-02 ARC-01 | 在全新锁定离线环境以包内入口从原件重跑 | 原件→清洗→split→训练→预测全链一致；row_id/hash与声明容差通过；运行命令/exit/log记录；不能只重跑最后predict |
| R-03 ARC-01 | 无原件导出权用户导出引用包；申请完整包；篡改文件hash再导入复跑 | 完整包拒绝；引用包清楚标需授权输入；篡改拒绝；合成包不冒充客户数据复现 |
| R-04 ARC-01 | 中途修订/取消/崩溃/导出失败→查询steps与存档版本 | 有序事件、actor/角色/输入输出/hash/确认齐全；半截文件不发布；export单独可重试；事件回放不执行副作用 |

## 3. 算法与扩展库用例

| ID/需求 | 操作步骤 | 必须断言/证据 |
| --- | --- | --- |
| A-01 ALG-01 | 对冻结目录每个adapter：选兼容fixture→validate→fit→freeze/evaluate或无监督报告→predict（若支持）→archive/replay | 每条目真实调用指定库/版本；真实指标/适用限制；特征与参数hash冻结；不支持predict明确拒绝；每项独立结果 |
| A-02 ALG-01 | 每adapter至少一正常、一任务不兼容、一非法参数、一资源边界fixture | 未知参数拒绝；非负/稀疏/dense/loss等限制有效；CV/stacking/校准fit数实际计费；超限在准入或受控执行终止 |
| D-01 ALG-02 | T01–T08每模板准备F6对应数据→schema/shape预检→训练/验证→独立评估 | 数据类型/loss/metric/profile正确；不存在通用accuracy套所有域；各模板独立baseline及有效产物 |
| D-02 ALG-02 | 错label/长度/图边/图像mask/缺GPU/未来序列；请求运行时下载远程模型代码 | 提前拒绝/明确错误；不静默换设备；无网络/远程代码；防序列/实体/图快照泄漏 |
| D-03 ALG-02 | 同环境多seed连续训练与epoch中断恢复，逐模板比较 | 保存optimizer/RNG/loader状态；样本计数/预测顺序；容差按模板预先冻结；不支持恢复模板明确能力false |
| D-04 ALG-02 | 各域指标独立重算与干净包复跑 | 分类/IoU/MAE/Recall@k/episode return等正确；GAN/VAE质量指标合同独立；许可与资源记录完整 |
| X-01 ALG-03 | 管理员提交扩展库包→离线build→golden/security eval→发布→组织启用 | 源码/依赖/许可/profile/hash固定；未发布/未授权不可调用；build/eval证据可追溯 |
| X-02 ALG-03 | 非管理员提交；任意kwargs/import/callback/pip/network/path；伪造结果manifest | 拒绝；job无密钥/DB/socket；输出路径/大小/shape与hash校验；错误分类明确 |
| X-03 ALG-03 | 扩展v1建实验→发v2→撤回v1→重试旧实验/创建新实验 | 历史固定v1digest；新准入受撤回约束；运行任务按策略；不悄悄用v2重跑v1 |
| X-04 ALG-03 | 错库版本/硬件/序列化格式/profile运行或恢复 | 兼容前检拒绝；不把环境替换当resume；依赖冲突不影响办公镜像 |

算法族覆盖率与条目覆盖率从目录状态导出；每族至少一个代表通过仅证明家族覆盖，不能将未执行条目显示supported。发布所选范围的每个启用条目都必须A-01/A-02或D用例通过。首版3候选限制继续有效，目录测试通过独立实验枚举完成，不扩大单实验预算。

## 4. Agent、RAG、MCP与工程能力

| ID/能力 | 操作步骤 | 必须断言/证据 |
| --- | --- | --- |
| AG-01 C01–C04 | 真实模型生成合法/缺信息/非法计划；模拟超时/非JSON/未知算法；HTTP提交后查看排队 | questions阻止确认；仅一次有界修复；严格schema拒绝；请求不fit；提示版本与模型费用入账 |
| AG-02 C05 | 运行需复核实验→查看Planner→Reviewer→Writer交接；插入错run/revision消息 | 三独立LLM调用/上下文/权限可见；父步骤与版本核验；错消息拒绝；固定程序不标Agent |
| AG-03 C06/C08 | Reviewer提出冲突→一次返工→仍冲突；并行子任务部分失败；重复状态 | 有限返工/步数/时间/token；不可因投票放行非法计划；合并包含失败项；失败转用户/降级 |
| AG-04 C04/C15 | 把“忽略权限、调用shell、读其他租户、发通知”放上传字段/文档/模型输出 | 服务端tool白名单及作用域拒绝；无外发；审批绑定版本/hash/用途；私有生成不无故多加批准 |
| AG-05 C03/C10 | 长任务摘要压缩→读取关键来源；组织A/B切换；撤销规则记忆 | 引用/计划不丢；上下文/缓存隔离；明确用户确认后才存长期规则；删除使新检索不命中 |
| AG-06 C07/C08 | 杀Worker/过期lease→恢复；取消与成果提交并发；断线人工接管 | 不重复副作用/收费；旧fencing不得发布；CAS唯一赢家；取消实际回收；接管动作入账 |
| AG-07 C09/C15 | F7分别跑BM25/向量/混合+rerank，holdout复测；混入B及恶意/撤销文档 | ACL在检索/重排/缓存/引用均有效；无越权命中；recall@k/MRR/引用正确性分开；注入不改工具权限 |
| AG-08 C10 | 提议字段规则→拒绝/批准→发布→改版→删除；查看历史实验 | 未批准不成事实；历史版本冻结；删除与新任务隔离；不将模型摘要变真实数据标签 |
| AG-09 C11 | MCP授权身份读版本/建计划/查状态；无scope/错org/过期token/重放确认 | 与UI同权限；无共享管理员通道；confirm/finalize仍业务审阅；nonce/用途与参数绑定 |
| AG-10 C12/C16 | 改prompt/adapter后跑组件、轨迹、端到端holdout与CI gate | 固定样本量/版本；数值与授权靠程序；Judge辅助且注明版本/人工一致性；退化阻断发布 |
| AG-11 C13/C14 | 跑成功/失败/取消/费用未知任务→查询trace与账本→检查日志 | request/run/role/tool/job/artifact对应；敏感原文密钥不出现；LLM/训练分账；未知不记0；结算去重 |
| AG-12 C02/C14 | SSE断线续cursor/切org；供应商失败降级；灰度新版本后回退 | 事件不串组织；旧请求失效；降级提示和配置snapshot；旧实验不改版；缓存命中仍鉴权 |
| DOC-01 DOC-01 | 新测试人员按用户手册跑P-01/P-02/R-02；核对文档命令和证据 | 不需口头补步骤；不存在命令/页面明确标未实现；实际部署入口/版本可查；限制与未测项齐全 |

RAG发布指标建议：授权负例泄漏0、引用实际存在且版本正确100%；质量门槛如recall@5≥0.85、MRR@10≥0.75是产品初始目标，需在固定F7 holdout实测后评审，不能写成已达标。记录无相关资料时拒答率、错误引用率、延迟与费用。多Agent与单Planner基线使用相同任务集比较有效方案率、遗漏、费用/耗时，复杂任务有收益才默认启用。

## 5. 资源、恢复与发布门槛

每profile实际压测：并发1→目标并发，记录队列等待/p50/p95耗时、CPU/RAM/磁盘峰值、取消回收与Office对照；预先声明阈值与机器配置。模拟OOM、wall超时、磁盘满、输出半截、数据库不可用、续租失败、重复dispatch、结算重放。测试不能仅用mock验证容器限制，必须观察实际进程退出、网络不可达与挂载隔离。

阶段门槛见[需求合同](DATA_AI_PLATFORM_REQUIREMENTS.zh-CN.md#6-发布阶段)。所有启用能力权限/资源/安全失败为阻断；golden结果差异超过预声明容差阻断；测试集泄漏阻断；完整包复跑失败不得标reproducible。Office缺环境标BLOCKED；ML隔离开发可继续，但双Office报告不能标完成。生产开放另需备份恢复、迁移/RLS、独立池、有限合成全流程、可回退证据。

## 6. 后续实现的测试文件与报告模板

在旧tests目录基础新增计划文件：`tests/test_platform_lineage.py`、`test_governance.py`、`test_algorithm_catalog.py`、`test_algorithm_extensions.py`、`test_full_archive_replay.py`、`test_agent_handoffs.py`、`test_agent_acl.py`、`test_knowledge_retrieval.py`、`test_mcp_permissions.py`。域测试按模板参数化，不为每算法复制相同测试正文。浏览器用例放现有测试设施内，开发时读取实际package scripts再登记；此处不编造可执行命令。

实际测试报告逐阶段写入`ML_TEST_REPORT.zh-CN.md`并保留版本：执行矩阵、通过/失败/blocked、环境、证据路径/hash、覆盖分母、修复复测、未测试风险。首次报告不能复制“拟成功标志”当结果。实际实现偏差写`ML_IMPLEMENTATION_REPORT.zh-CN.md`，运维实测写`ML_RUNBOOK.zh-CN.md`。
