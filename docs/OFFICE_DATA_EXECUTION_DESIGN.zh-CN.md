# Office与数据工作流：可落地详细设计

日期：2026-10-13；状态：开发基线。范围来自OFFICE_FEATURE_BACKLOG与DATA_ML_LONG_TERM_ROADMAP；本文件描述实施目标，交付记录单独注明实际完成内容。

后续设计与新验收标准：以[总索引](OFFICE_DATA_DESIGN_INDEX.zh-CN.md)及[双环境标准](OFFICE_DUAL_ENV_ACCEPTANCE.zh-CN.md)为准，Excel／PPT／ML／PyTorch拆成独立R2–R5。办公正式交付必须WPS与Microsoft Office均通过，LibreOffice仅预检查；当前Word R1尚未满足双环境门槛。

## 1. 交付边界与实施顺序

R1：Word原件副本编辑、结构检查、样式／标题／图片／页眉页码／目录／摘要、处理记录、验证分级。R2：Excel清洗、数据版本、独立核对、原生报表和PPT模板。R3：受控表格ML。R4：PyTorch专项与独立计算Worker。远期ML不挤占R1的Office正确性验收。

共用现有身份／RLS、任务、模型预算、Worker与成果访问；不新增通用代码执行，不授予模型数据库／服务器／任意路径权限。源文件不覆盖；一个修改任务先明确一个目标Office文件，多目标需要拆任务或新增目标选择。

## 2. 模块、接口与数据

| 路径 | 职责与约束 |
| --- | --- |
| app/workbench/contracts.py | 严格WordOptions／HeadingAssignment，限制字段／枚举／长度／数量；WorkPlan.word可选，兼容旧计划 |
| app/workbench/word/inspect.py | 段落ID、原文校验、标题候选、图片／字段／分节、风险与截断；不从文件执行指令 |
| app/workbench/word/edit.py | 原件副本受控编辑、run级替换、样式与字段、原件hash／编辑记录；前置拒绝不支持复杂对象 |
| app/workbench/word/office_fields.py | 固定UNO入口，私有pipe与独立LibreOffice profile；更新索引／域，保存docx，不处理远程文档 |
| app/workbench/runner.py | 固定工具路由、包检查、输出验证和转换；连接Word模块；没有生成代码eval |
| app/workbench/workflow.py | bounded模型输入，结构化计划验证、截断声明、文件目标检查、发布记录 |
| app/workbench/process.py | 服务密钥隔离、时限；当前非强沙箱，长期独立job隔离待做 |
| console/apps/web/src/components/workbench/Workbench.tsx | 操作示例、编辑结果、警告与实际校验标签，使用现有下载／版本机制 |
| tests/test_word_editing.py | 文档结构、格式保留、字段、图片、表格、多节、异常拒绝与不覆盖 |

现有TaskRequest不变，Word任务kind=office，outputs含docx，assets只选一个目标docx。WorkPlan增加word对象，保存到原plan.json；日志／成果增加word-edit-log.json，不另建租户表。编辑元数据／验证状态进入原wb_outputs与结果warnings。请求对文件权限检查沿用API，Worker只读取已授权资产路径。

R2拟定app/workbench/data/{contracts,inspect,clean,lineage,validate}.py及excel/{workbook,validate}.py；R3 app/workbench/ml/{contracts,split,pipeline,evaluate,archive}.py；R4 app/workbench/torch/{dataset,train,evaluate,checkpoint}.py。以上后续路径尚未实现。DatasetVersion／Experiment以后通过migration新增租户／owner／父资源FK、FORCE RLS、版本hash、状态与配额，不将训练日志存进聊天历史。

## 3. Word操作模型

word字段：body_font／body_size、heading_font／heading_sizes、line_spacing、paragraph_spacing、headings[{paragraph_id,expected_text,level}]、center_inline_images、header_text、page_numbers／start／start_section／different_first_page、toc／toc_levels、abstract。均optional，未请求的操作不执行。模型只能选择现有段落与白名单操作，不能直接输出OOXML脚本。

字体只改名称与大小，不删除run级粗体、斜体、超链接和域；标题指定1–3级，用真实Heading样式／outline level；原编号不自动删改，复杂多级编号另设范围，不对编号字符串做猜测替换。文字替换保留原run属性，匹配跨run时以首run样式承接新增字，其余非匹配run不变；匹配跨链接／域边界则拒绝。表格、页眉页脚使用同样规则，合并单元格去重处理。

图片默认只处理行内图片所在段落；图片与正文混排／浮动图片／文本框不静默重排，显示未处理警告或拒绝本次对齐。页眉字段写入独立段落；已有内容保留／冲突报告。页码PAGE域按实际section处理，默认保持分节；明确重启时校验section与start，保留第一页设置；不同页眉页脚链路不得重复插入。

TOC使用真实字段／Heading，采用带工具tag的内容区便于幂等替换；既有非工具目录先拒绝自动替换，要求用户明确处理。摘要来自已供应材料，标记独立区；长文模型只看到节选时不得称全文摘要，需明确节选范围或分块后再做全文。摘要不得改写原文或占用原有标题。

## 4. 前置边界与错误

| 边界 | 行为 |
| --- | --- |
| 多个docx／无目标却要求编辑 | 不猜目标，要求选择一个文件；新建docx另走生成 |
| 空／损坏／加密／扩展名伪装 | 上传422或任务明确失败，原件保留 |
| zip超过100MB／5000条、重复或危险条目 | 拒绝，不展开或执行 |
| 宏／嵌入OLE／外部导入内容 | 拒绝当前修改；外部链接不自动下载 |
| 未决修订／文档签名／保护 | 不自动接受修订或破坏签名，不绕过保护；要求提供可编辑副本 |
| 模型op未知／ID越界／expected_text不符 | 计划校验失败，不忽略、不生成“成功”文件 |
| 正文未提供完整／超过限额 | 标记节选；全文摘要与全篇层级识别须单独分块，首版拒绝冒充完整 |
| 原目录／原页码冲突 | 明确保留／替换规则；不追加第二份目录，不把静态数字当PAGE字段 |
| 没有LibreOffice／UNO／微软验收环境 | 字段可写入但验证标pending/unverified；不声称页码正确 |
| 更新／转换超时或失败 | 保留可检查副本与警告，字段更新不标通过；结构破坏则不发布docx |
| Worker崩溃／重试 | 源hash＋冻结计划复跑；工具tag幂等；产物唯一；现有lease检查继续生效 |
| 取消／租约改变 | 不发布产物；子进程树取消与强fencing仍为工业化缺口，不宣称已解决 |

内容保留检查：编辑前后段落／表格／图片／超链接／section记录，计划修改以外不得丢失。严格结构检查与视觉检查分别记录；转换成功不等于视觉质量合格。

## 5. 域更新与部署

Linux文件库负责OOXML编辑；LibreOffice UNO固定脚本使用私有pipe更新DocumentIndexes及TextFields，再保存新文件。每任务独立profile／随机pipe，固定本地路径；禁止宏、链接自动更新和交互对话，超时终止工具进程并清理。系统python3与python3-uno需要在镜像安装；无需向模型暴露UNO接口。

Word与LibreOffice兼容差异需目标版本测试；只有“字段刷新成功”证据时标updated_by_libreoffice，不标Microsoft Word已验收。目录验证区分实际索引数量、Heading来源、字段存在、渲染页码。生产图像检查包括目录、正文、图片、页脚和末页。

部署沿用现有Vercel前端／腾讯云执行后端；保留Console-playground1修复，不用旧compose覆盖MODEL_KEY；镜像只更新执行服务与Worker，资源峰值独立监测。R1不新增GPU依赖，不变更客户数据／密码。

## 6. 数据与ML关键约束

清洗产生新数据与schema／quality／lineage／计划／代码hash。记录row_id、字段类型、缺失／重复／异常；无业务键不自动去重；金额精度／时区／日期明确；空输入、重复列名、多对多Join、公式缓存缺失、CSV编码与前导零分别处理。

ML必须确定目标、预测时点、标签与样本单位；train/validation/test按时间／主体正确划分，fit型预处理仅训练集学习；候选有限、基线对照、测试集不用于调参。DatasetVersion+Experiment保存数据／划分hash、环境、seed、超参、训练日志／checkpoint／预测／报告；相同固定环境按指标容差复现，不承诺跨硬件按位相同。

训练独立队列／Worker／预算，受控模板、无密钥／默认无网络，不执行用户上传pickle或任意代码。CPU表格实验先行，PyTorch/GPU后行。每阶段准入、数据量／计算预算、取消／恢复、租户隔离都有单独测试；ML结果不意味着因果或业务决策自动执行。

## 7. R1验收矩阵与后续发布记录

自动：普通／跨run／表格替换保留；Heading精确定位；源文件不变；字体／图片／PAGE／TOC字段；重复执行；多section；已有目录／修订／签名／保护拒绝；未知op／ID冲突拒绝；长文摘要范围；converter失败状态。

集成：真实模型计划→受控编辑→UNO更新→docx/PDF/日志→权限下载；Microsoft Office目标环境另验，不以Linux结构检查替代。测试记录每次失败／修复；生产使用合成资料，不读取现有私有文件。

后续在本文件末尾追加实际交付记录；未完成项保留，不因开发启动就改写为通过。

## 8. R1实际交付记录

2026-10-13：Word结构识别／受控副本编辑／字体与Heading／独立行内图片／页眉PAGE／TOC／摘要／日志／真实字段更新与PDF已接入并上线。生产镜像先独立验收，真实模型任务a1b924b5-ca67-4b99-a728-4bde270b42a1通过，最终59项Python回归通过、3项跳过。参见WORD_R1_DELIVERY.zh-CN.md。

设计目标中的方案前置预览／调整尚未实现；多级编号／自动新分节／旧目录替换／复杂对象全面保留尚未实现；ML与Excel/PPT深化仍未实施。Microsoft Word真机验证未完成。只有Linux排版与合成样本通过，不视为全场景工业级。
