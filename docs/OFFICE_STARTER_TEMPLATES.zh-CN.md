# 办公源稿模板交付与验证

日期2026-10-14。版本office-starter/v1。交付三组共6个文件：项目周报、项目方案、会议纪要，每组DOCX/PPTX各一份，提供字段说明、自然语言指令、SHA清单。模板在templates/office-starter/v1，打包文件data/office-starter-templates-v1.zip。

## 用户使用

[使用说明与可复制指令](../templates/office-starter/v1/README.zh-CN.md)。上传唯一目标模板，在Office页粘贴材料与编辑要求。规划器生成精确文字替换，现有编辑器产出新副本。不覆盖原件；不会自动新增/删除PPT页面。网站内置模板卡片、结构化字段绑定与动态分页尚未接入。

## 模板合同

Word为A4、微软雅黑正文11磅，Title黑色24磅、Heading 1为13磅，页脚PAGE域；初始表单各1页，填入长内容可能自然分页。PPT为16:9，周报4页、方案5页、纪要4页，标题42/48 CSS像素、正文26像素，所有字段是普通可编辑文本。没有宏、外链、动画、分组、SmartArt、嵌入图表。项目方案PPT无报告周期字段，DOCX有，不能强制对不存在的字段执行替换。

字段以单独run的【字段名】出现。PPT每字段建议最多50字，项目名称24字；具体Word建议值见spec.json。先概括后填充，不静默截断事实。未提供字段写待确认；会议建议不能升级成决定，成本不能凭空补数。

## 验证证据

- PPT使用Artifact Tool生成，包结构、几何、字体与重新导入检查通过，收据在data/office-starter-build。首次误用fontFamily导致字体策略检查拒绝，改为文档接口typeface后通过；前置失败不计通过。
- 6份模板全部占位字段使用现有Word/PPT编辑器精确替换通过；PPT标题/正文框容量检查不以超小字号规避。初版短标签框统一字号后容量不足，修订标签/正文高度后重新验证。
- Microsoft Office 16.0与WPS兼容接口12.0逐份只读打开、导出PDF；每套3页Word+13页PPT共16页，双环境32页逐页视觉检查。Word原模板默认Title边框和东亚theme字体覆盖被清除后复测，最终没有标题蓝线、缺字或裁切。
- 内置render_docx.py因本机缺LibreOffice不能运行；本轮使用实际Microsoft/WPS原生导出＋Poppler页面检查，不冒称LibreOffice检查通过。
- 线上真实模型周报PPT：0a2324a8-d3e1-4b00-a0d7-97365e7d036a，4页，10个字段值逐个一致，无残留占位符，签名下载SHA通过。
- 最终Word会议纪要：3eb4cbad-0c86-4428-a980-50b8eb645ed7，10字段一致，无残留，签名下载SHA通过。先前纪要dd1d902b-d894-4d06-9ebd-b4ef048e45ef属于旧样式模板，保留历史但不代替最终版本证据。

原生打开/导出记录在data/office-starter-build/{microsoft,wps}/acceptance.json，hash绑定模板；真实模型成果在data/office-starter-live/<任务ID>。本轮没有对全部三组/两格式做真实模型填充，也没有逐份测试原生双向编辑保存；不得把空模板打开与视觉通过扩为任意填充成果全部兼容。客户文件与长文本仍需独立核对。

## 逐文件职责

templates/office-starter/v1/spec.json登记字段、章节、页数和建议容量；README提供使用步骤和提示词；scripts/build-office-starter-docs.py构造DOCX；scripts/build-office-starter-ppt.mjs构造PPTX及结构/字体/导入验证；scripts/verify-office-starter-native.py只读合成副本导出且拒绝已有用户文档；scripts/verify-office-starter-live.py进行两条合成真实模型填充与下载校验。没有改动生产执行器、账号、OAuth或ML接口，本轮不需重建生产服务。
