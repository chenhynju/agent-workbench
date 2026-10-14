# 办公与分析工作台操作手册

更新：2026-10-14。入口 https://agent.purelamp.uk/workbench 。当前范围及真实测试结果见[本轮交付报告](OFFICE_COMPLETION_REPORT.zh-CN.md)。

新增Word编辑的操作示例、目录／页码状态和拒绝条件见[Word R1交付说明](WORD_R1_DELIVERY.zh-CN.md)。编辑任务只选一个目标docx；原件保留，输出新副本。

## 登录与模型

使用管理员或有agent:create权限的成员账号；审批者默认不能创建任务。临时密码保存在本机 production-login.local.txt，不在文档中公开。正式交付前由操作员轮换。修改密码撤销旧会话，需要重新登录。

工作台默认已有可用的DeepSeek方案。添加备用模型前参阅MODEL_BACKUP_AND_DELIVERY.md。没有key/价格/endpoint的方案不能选择，不能把占位项当可调用服务。

Playground已接通默认deepseek-flash，可以新建会话并聊天；Office文件编辑在办公任务页面执行，不由普通聊天消息直接修改。API网关入口仍收纳。“用量与配额”分别显示Agent工作台/旧调研与对话控制台，不把某一来源的0用量视为全平台0用量。

## Office生成

1. 选择“Office制作与编辑”。
2. 输入目标，例如“根据项目材料制作6页汇报PPT和Word简报”。
3. 在材料框粘贴资料，或上传文件，每个最多10MB、每任务最多5个。
4. 选择Word/Excel/PowerPoint等成果；勾选允许把任务及所选材料正文/概要发送给团队模型。
5. 点击开始，查看任务状态；完成后先获取文件，再预览/下载。
6. 验证提示区分文件结构、转换和公式，缺少验证不能视为全部通过。

“本次新任务的输入文件”才会用于下一次提交。历史文件库默认折叠，需要主动“选为本次输入”；同名文件核对上传时间和大小。“移出输入”只取消选择。已提交任务的输入来源与新任务选择分别显示，查看旧任务不会自动选取其文件。

Office文件、数据分析、资料整理卡片分别进入办公、分析和PDF资料页面。概览的API Keys、会话、成员和调用数字可以点击进入对应管理页。

修改文件：上传原DOCX/XLSX/PPTX，描述明确替换文本或Sheet/单元格；成果是新文件。复杂图表、批注、动画、外链、VBA与格式无损保留需要单独验收。不要把业务唯一原件交给未测试的宏。

修改成果：选择旧任务→“修改/补充信息”→在说明中填写新要求→创建新任务；历史结果保留。若需要编辑上一版原生文件，下载后将它作为新输入上传。

## Excel

示例：“制作预算表，软件100元、服务200元，总计用SUM公式”。下载后核对公式和数值。服务器LibreOffice会重算受支持公式，并给出验证状态；SUM样本总计已验证300。

当前支持SUM、AVERAGE、COUNT、COUNTA、MIN、MAX、IF、IFERROR、ROUND、SUMIF/SUMIFS、COUNTIF/COUNTIFS、ABS。禁止网络/DDE/外部工作簿公式。不要用“重算没报错”代替业务金额核对。

## 数据分析

1. 打开 /analytics，上传CSV/XLSX。
2. 使用准确字段名，例如“按region汇总revenue求和，生成柱状图和Excel”。
3. 指明筛选、统计口径、日期字段或图类型；目标缺关键字段时补充。
4. 查看实际计算表、图表、metrics.json、CSV/Excel及analysis.py。
5. 重跑：将原输入放到脚本旁，命名source.csv或source.xlsx，安装所需pandas、NumPy、Matplotlib、seaborn、openpyxl后执行。

基础分析支持分组、筛选、常用聚合、描述统计、按日/周/月/年分桶；柱/线/散点/直方/箱线/相关热力图。最多10万行/100列。不执行用户任意Python；预测训练由独立ML功能负责。

### 清洗与原生Excel报表（R2）

分析页勾选先审阅清洗/报表方案，上传1～5个CSV/XLSX。示例：“按订单号标记重复，金额转换为两位小数，非法金额隔离；按region汇总revenue，生成原生柱状图与核对表。”检查字段、关联基数、去重是否删行、日期、异常策略、指标精度；需要修改时保存新revision，再确认当前方案。未确认前不生成成果；确认后输入hash变化阻断执行。

支持同结构追加及受控关联，右表重复键可能导致金额膨胀时拒绝。默认去重标记，不擅自删除。空金额不自动当0，超精度金额需要明确舍入；表头重复、多Sheet未选、公式/宏/外链源和未允许的隐藏数据需要处理或明确选择。限制还包括50万单元格、汇总200组、图30组。

下载report.xlsx、dataset.json、cleaned.csv和processing-log.json。Excel含原始/清洗明细、异常、核对、汇总和图表；先对账再使用。原生图表和SUM合计可在Office/WPS编辑，但手改原始明细不会自动重新清洗或生成汇总。重算业务结果应建立新任务/版本。CSV危险文本前缀安全转义，JSON保留原值。

### PPT制作与普通源稿整理

示例：“根据这些合成材料制作6页PPT，emerald主题、微软雅黑、标题32磅正文20磅，含封面、双栏、总结、备注及页码。”支持emerald/slate/night固定主题；完整品牌模板导入尚未实现。材料不足不能让模型编造数字。

编辑已有稿只选一个普通PPTX，明确“不追加页面，保留正文、背景、对象，标题30磅、正文18磅”。保留现有页脚页码时补充“不要新增页脚或页码，page_numbers=false，footer_text为空”。精确替换限同一文本run；跨run、未找到文字或容量不足会拒绝。含动画、SmartArt、分组、宏、外链、嵌入对象或复杂媒体的源稿暂不支持整理。

分析结果可以生成原生柱/线图，数值由程序实际计算注入；其他图可能是明确标注的图片。支持新稿原生图表不意味着支持编辑含嵌入图表工作簿的任意源稿。完成后核对页数、文字和图表；最终兼容性需对本文件的Microsoft/WPS版本分别验收。

### 日历会前邮件提醒

完整步骤见[配置与实收验收手册](CALENDAR_EMAIL_REMINDER_SETUP.zh-CN.md)。本人连接Google账户，创建会议时明确确认提醒与提前分钟；邮件由Google发给所授权账户的邮箱。界面回执只验证Google提醒配置，不证明收件。当前用户网络无法访问Google、生产connected=false；未创建测试会议或验证邮件送达。网络恢复后本人授权再测试，不重复盲目创建事件。

缺失值、单位、样本范围需复核；相关不能证明因果。复杂金额/财务模型需约定精度和对账标准，不建议凭生成报告直接做财务决策。

## PDF与会议纪要

PDF：上传可检索文本PDF，选PDF摘要与目录，要求页码来源。pdf-extraction.json保存正文和书签。扫描件当前不能OCR；加密或超过200页拒绝。长文有字符/模型节选上限，不能把节选摘要视为全文审阅。

纪要：粘贴会议文字，选择会议纪要；要求议题、决定、待办、负责人、期限。未明确项目会标待确认。没有音频录制/转写；不自动发送纪要给他人。

## VBA

说明Office应用、版本、工作簿结构、目标和测试例，选择VBA源码。下载module.bas和VBA-README.md。在自己的测试副本中打开VBA编辑器，导入/编译并按测试说明运行。

服务器不编译或执行VBA；复杂宏可生成/解释/修改，但源码生成成功不等于宏正确或安全。先人工审阅覆盖/删除/外部调用等动作，不能在真实唯一业务文件上直接运行。

## Google Calendar

参阅GOOGLE_CALENDAR_SETUP.zh-CN.md获取凭据。已配置Client ID/Secret不等于账号已授权。

1. 登录 /calendar，点击连接Google Calendar，用测试账号授权。
2. 页面显示已连接后，可查看未来七天的实际事件。
3. 用自然语言整理会议草稿，或手工填标题、开始/结束时间、参加人邮箱。
4. 核对浏览器时区和日期，勾选允许创建/发邀请，再点击确认创建。
5. 查看event ID与Google链接。结果unknown时点击核对，不要改requestId盲目再次创建。

只有已授权的本人日历忙闲可验证；参与者可能未知，创建不等于被接受。当前无会议室、线上会议链接、改期/取消和自动后台对账。Testing模式与测试用户限制按Google控制台提示处理。

## 运维与备选部署

生产源码 /opt/agent-workbench/releases/20261014-office1；配置 /opt/agent-workbench/shared/.env.production；文件 /opt/agent-workbench/shared/workbench-files；凭据不打入镜像。

```sh
cd /opt/agent-workbench/releases/20261014-office1
docker compose --env-file /opt/agent-workbench/shared/.env.production -f compose.backend.yaml -f compose.office.yaml ps
docker compose --env-file /opt/agent-workbench/shared/.env.production -f compose.backend.yaml -f compose.office.yaml logs --tail 60 worker execution-api console-api
python3 scripts/backup-database.py --verify
```

不要输出compose展开配置。备份数据库不等于备份文件；必须另备份workbench-files及加密密钥并实际恢复核对。当前文件存同一服务器，未实现异地灾备与保留清理。

回退：暂停新任务准入，检查在途动作，保留新数据表与文件；不要删除迁移后的schema。旧版本未必能解释新任务，不能直接恢复旧数据库覆盖新结果。

前端备选配置 compose.frontend-fallback.yaml、deploy/nginx-office-fallback.conf、deploy/Caddyfile.frontend-fallback。当前Vercel已工作，不自动切换DNS或安装抢占80/443的Nginx。备选需要安装Nginx、验证Next.js、内部代理和资源占用后，才给agent.purelamp.uk切DNS；其他站点不变。

## 常见问题

- 未配置：填写key、模型、完整endpoint、host和价格，重建API/Worker；不是只填key。
- 上传失败：检查10MB/格式/网络、ticket是否过期；重试重新发ticket，避免重放旧授权。
- waiting_input：补充实际必需信息，不靠模型猜金额或字段。
- 公式未验证：不要信任默认0缓存，使用受支持重算并核对。
- 扫描件无正文：先OCR后上传。
- Google授权失败：检查Web客户端、精确回调URI、测试用户、scope与浏览器cookie。
- 任务失败：查看执行记录，保留错误和输入hash；不要宣称产物全部通过。
