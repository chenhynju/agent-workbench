# R2 Excel清洗与原生报表详细设计

日期：2026-10-13；状态：设计待实施。验收必须满足OFFICE_DUAL_ENV_ACCEPTANCE。首个业务闭环为门店销售月报；清洗底座同时服务后续ML。当前单表分析v3保持兼容，不视为本设计已实现。

## 1. 用户流程与范围

上传→选择Sheet／Table／表头→数据画像→自然语言目标→字段映射／业务口径→清洗与报表计划预览→必要澄清→确认→执行→独立对账→Sheet预览／下载→双环境验收→沿用规则更新。

首版支持CSV／XLSX、同构追加、按明确键去重／标记、类型／日期规范化、筛选、受限一对一／多对一Join、分组指标、普通函数、原生表格与柱／折线／散点图。初始设计预算每任务最多5文件、10MB/文件、合计10万输入行、100列、8个输出Sheet；不是每文件10万无限累加。临时空间／输出大小、总CPU时限另受job配额控制，超过先失败而非截断报表。

Parquet导出作为数据包扩展；原生透视／切片器／Power Query、xls／xlsb、宏、外链、任意Python、任意已有复杂工作簿无损编辑不是首版基础承诺。后续加入也须双环境case通过，不能用静态汇总替代透视刷新。

## 2. 输入检查与结构识别

包检查沿用10MB压缩／100MB展开／5000条上限，加重复／危险路径、外部关系、宏／嵌入、签名／加密／保护拒绝。源文件hash冻结，不修改原件。CSV只接受确定编码UTF-8/BOM与显式选择的GB18030，自动检测只提出候选，歧义必须确认；分隔符、引号、多行单元格、重复表头、空文件和空Sheet单独处理。

XLSX读取顺序：Sheet清单／可见性→Excel Table或指定区域→表头行→业务行。合并表头不猜多级映射；隐藏行／列、过滤掉的行是否纳入在计划中明确。读取公式和缓存分别记录，无缓存时不能当空值或0，需受控引擎重算或要求用户提供静态数据副本。按文件date1904元数据解释序列日期；保留原始值／单元格引用。身份证／SKU／订单号等默认字符串，长整数／前导零不能因pandas推断而丢失。

画像输出：行列数、类型候选、缺失／非法／重复、日期区间、有限样本、源坐标和敏感列提示。首版全数据由程序解析，LLM只看受限schema／摘要／经允许样本，不用LLM节选代替全表处理。

## 3. 严格计划合同

DataPlan包含schema_version、source_refs[{asset_id,sha256,sheet,range,header_row,include_hidden}]、column_map、column_types、operations、output_mode、validation_rules、assumptions、questions。每op有id、type、input_version、args、expected_cardinality及on_error(fail/quarantine)；未知字段／op拒绝。

允许op：append（列兼容／来源列）、cast（明确失败策略）、trim、normalize_date（format/timezone）、dedupe（keys、keep=first/last/mark、稳定排序）、filter（类型化比较）、join（keys、how、one_to_one/many_to_one验证）、derive（表达式AST白名单）、group_aggregate、sort。表达式不可访问属性、调用任意函数、导入、文件或网络；不使用eval。fuzzy match仅输出候选，不自动确定财务匹配关系。

ReportSpec包含business_type、metric_defs[{id,source_columns,rule,unit,decimal_scale,rounding,missing_policy}]、period、comparison_period、dimensions、sheets、charts、formula_targets、template_ref、refresh_contract。指标不是自由文字直接执行，用户确认模板映射到受控函数。

销售示例：先按订单明细粒度确认订单号＋行号键；净销售由销售和退款的明确日期／币种／税口径计算；毛利与毛利率的成本覆盖范围分开披露。无上月不算环比；分母0显示不可计算，不用0%掩盖；不同币种不直接相加，汇率需授权版本数据。缺成本不能填0制造毛利。使用Decimal或经验证的整数最小货币单位计算，定义逐行／汇总舍入差异，不依赖浮点显示“看起来相同”。

## 4. 数据表、状态与API

执行服务拥有：
- dataset_versions(id,tenant,owner,parent_id,schema_version,status,source_manifest,schema_json,quality_json,content_hash,storage_key,row_count,created)；新版本immutable，修订建新ID。
- processing_plans(id,tenant,owner,dataset_ids,payload,payload_hash,status,revision,confirmed_by,confirmed_at,expires_at)；draft／needs_input／confirmed／executing／completed／failed／cancelled。
- processing_steps(id,plan_id,step_key,attempt,fencing_token,input_hash,output_manifest,status,started,finished,error_code)。唯一(plan_id,step_key,committed_revision)。
- office_report_specs(id,tenant,owner,plan_id,template_id,template_version,payload_hash,payload)；产物复用wb_outputs并新增明确validation_status或通过关联验证表计算状态。

所有主表RLS按tenant与SELF／组织授权；父子FK／复合tenant约束防错挂；API运行角色只读写被授权域，Worker服务角色不等于用户能请求任何dataset。没有跨服务随意写Prisma业务表。

Console公开接口（代理执行服务）：POST /api/v1/datasets/inspect；POST /plans/data（asset refs、goal、template）；GET /plans/:id；PATCH /plans/:id（If-Match revision，重新校验）；POST /plans/:id/confirm（revision＋payload_hash＋Idempotency-Key）；POST /plans/:id/execute；GET /datasets/:id/{profile,lineage,preview}（有限分页）；GET /tasks/:id；POST /tasks/:id/cancel。实际路由统一放现有/workbench命名空间或新增datasets/plans控制器，不得和旧任务路由含义冲突。

confirm不是只勾选前端：服务器重新校验成员、输入归属／hash、预算、模板状态、计划版本／期限。确认后输入、参数或模板变化必须重新确认；幂等重试不创建第二任务。执行完成以提交manifest为准，临时文件不登记下载。

## 5. 原生工作簿生成

建议销售成果：说明与口径、原始来源索引／必要明细、清洗明细、异常、月度汇总、图表、核对。源数据过大且会导致输出超限时明确采用受控数据包＋摘要，不静默缺行。xlsx单Sheet容量／字符串长度等格式上限在writer前预检。

新建工作簿使用XlsxWriter；受限现有工作簿编辑使用openpyxl，只在预检确认对象可保留时执行；不要借另存导致旧图形／链接／透视静默丢失。候选基础函数SUM、SUMIFS、COUNTIFS、AVERAGE、IF、IFERROR、ROUND、MIN、MAX；加入任何函数前必须两profile测试。外链／DDE／网络函数拒绝，普通字符串以=,+,-,@开头安全写为文本。

日期／金额／百分比格式与单位、筛选、冻结、表格范围、列宽、条件格式、输入验证、公式输入区保护、打印区域与重复表头由模板Spec控制。工作表保护仅防误改，不替代权限／文件加密。原生图表直接绑定真实单元格，不贴统计图片冒充；无数据／单数据点／负值／长标签／日期缺口各有布局规则。

明确refresh_contract：snapshot（重新任务更新）、parameter_formula（参数变化在文件内重算）、append_formula（新增表格行后公式范围扩展）。不同承诺分别测试；不宣称snapshot可自动刷新。首版动态模型只支持已验收表格／函数／范围，不默认生成Power Query连接。

## 6. 独立核对与失败处理

对账由独立reference计算或固定黄金值，不只是重复同一groupby。检查输入／清洗／排除／隔离行数守恒，join基数与行数，金额与分组／总计一致，空值和成本覆盖比例，日期期间与单位一致。输出重开、重算与错误单元格扫描，再进入双环境真实修改／重算／保存验收。

错误类：SOURCE_CHANGED、HEADER_AMBIGUOUS、TYPE_CONVERSION_FAILED、JOIN_CARDINALITY、METRIC_RULE_MISSING、FORMULA_UNSUPPORTED、RESOURCE_LIMIT、RECALC_FAILED、COMPATIBILITY_PENDING。必要歧义needs_input；硬错误failed；可隔离问题必须由计划允许且在quality中计数。格式问题不能自动转成另一种“成功交付”。

崩溃后按输入hash＋冻结计划＋已提交步骤恢复，临时文件带attempt ID，不读半成品；租约fencing保护最终提交；重试有次数预算。取消终止隔离job，已提交数据版本保留并标产自取消任务，完整报表未生成则不能accepted。

## 7. 前端页面与逐文件实现

/analytics增加数据结构、字段映射、业务口径和计划确认；/datasets/[id]有画像／异常／血缘／版本；成果页面显示Sheet分页预览、实际计算／兼容状态、原生对象说明、xlsx／数据包／日志下载；“沿用规则”检查schema漂移并形成新计划。

拟新增：app/workbench/data/contracts.py、inspect.py、types.py、clean.py、joins.py、lineage.py、repository.py、api.py；app/workbench/excel/contracts.py、metrics.py、workbook.py、formulas.py、charts.py、validate.py、workflow.py；migration office_data_v4.py；tests/test_data_cleaning.py、test_excel_report.py、test_dataset_rls.py、test_data_recovery.py。

Nest：modules/datasets/{datasets.controller,datasets.service,dto}.ts、workbench-plans模块；复用agents.service.ts签名上下文和allowlist。Next：DataSourcePicker.tsx、ColumnMapping.tsx、DataPlanReview.tsx、QualityIssues.tsx、SheetPreview.tsx、ReportOptions.tsx，修改Workbench.tsx与analytics/page.tsx；不把全部原始数据下载到浏览器进行计算。

## 8. 验收用例与交付门槛

EX-01同构多文件合并并有来源行；EX-02前导零／中文编码／日期系统；EX-03重复候选与去重规则；EX-04缺成本／退款／0分母／无对比期；EX-05Join重复键拒绝；EX-06危险公式／宏／外链拒绝；EX-07目标金额与独立基准一致；EX-08修改参数／追加行按对应refresh承诺更新；EX-09两套件图表编辑／重算／保存往返；EX-10租户拒绝／计划改参／过期；EX-11崩溃／取消／资源超限；EX-12空数据／非法类型／超过范围不截断。

完成条件：固定业务样本和所有必要异常case通过，xlsx无修复、核对通过、两profile兼容通过，完整操作／测试／恢复手册齐全。用这些证据再评价复核和返工时间，不以“xlsx生成成功”算完成。
