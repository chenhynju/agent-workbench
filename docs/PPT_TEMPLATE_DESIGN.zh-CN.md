# R3 PPT模板、原生内容与统一样式详细设计

日期：2026-10-13；状态：待实施。默认生成8–20页、16:9品牌汇报；WPS演示与Microsoft PowerPoint双环境通过才正式accepted。基础文稿生成v3不等同本设计完成。

## 1. 两条产品流程

制作：材料／已核对指标→选择品牌模板／受众／目标→大纲与来源预览→确认→分页／版式→原生对象生成→检查→审阅修订→双环境验收。

整理已有文稿：上传一个pptx→母版／版式／shape／字体／图表清单→可改范围及未支持对象→样式计划确认→副本编辑→对象保留核对→双环境验收。首批以生成闭环为主，已有文稿样式整理单独发布，不承诺复杂动画／插件对象全面无损。

默认模板类：封面、章节、要点、双栏、图文、表格、图表、总结／行动项。复杂设计先通过模板，不让模型任意指定坐标或直接写DrawingML。用户说“一键制作”仍可在资料和默认模板充分时直达大纲确认；缺关键事实／页数冲突必须提示，不能填造数据凑页。

## 2. 模板合同与存储

TemplateManifest：id/version/hash、tenant／owner或global_readonly、kind=ppt、status(draft/validated/retired)、aspect_ratio、theme_fonts/colors、layouts[{layout_key,master_ref,placeholder_ids,content_types,capacity,min_font,max_font,safe_bounds}]、supported_chart_types、footer／page_number_policy、licensed_asset_refs、compatibility_profile_refs。

模板文件对象存储只读版本；控制域模板表归Console Prisma：office_template、office_template_version，组织字段／creator／status／manifest_hash／storage_ref／parent_version／created。平台内置模板明确全局只读，客户模板按组织隔离；没有权限时不能猜ID取文件。上传模板预检宏／签名／外链／嵌入／OLE／未知对象，字体与图片权利记录，不自动下载外链资源。

模板验证与单成果验证分开。模板更新生成新版本，旧任务固定版本；退休版本不可用于新任务但旧成果可追溯。上传任意pptx不能自动当成可执行模板，需管理员标定版式与占位符并完成双环境验证。

## 3. 大纲和内容计划

PresentationSpec：schema_version、source_refs(hash／page／dataset_version／metric_id)、template_ref、audience、purpose、language、slides[{id,layout_key,title,blocks,notes,source_refs}]、style_overrides、page_policy、warnings/questions。Block为typed text/table/chart/image，数据引用和生成叙述分开。未知布局／对象／越界引用／缺来源数据拒绝。

ChartBlock保存chart_type、dataset_ref／metric_ref、category／series选择、单位／时间区间、decimal_scale、axis／legend配置；数字来自冻结真实计算，不从LLM生成数组。既有Excel指标通过权限读取其数据版本与指标manifest，不从PPT图片逆推出数值。

摘要／结论引用来源；明确区分观察、假设、建议，不推断因果。超长材料先形成带完整性标志的分块资料版本，缺失范围不能被模型摘要掩盖；PPT页数不足时建议精简／拆分或附录，不静默丢重要内容。

## 4. 生成与样式引擎

沿用python-pptx，封装template、layout、text、table、chart adapter；从模板slide_layout新增，不依赖未验证的“任意克隆幻灯片”私有API。必须使用低层OOXML时集中封装、版本锁定、往返测试；不能散布XML字符串拼接。

文字、表格、支持图表使用原生对象；原生chart包含可编辑嵌入xlsx数据及一致缓存，图片只用于照片／授权插图。若需要图表图片降级，用户明确同意且标签显示非原生，不能满足原生图表验收。diagram可用原生shape的固定模板实现，不把所有复杂结构贴图后称可编辑。

统一样式通过theme／master和受控对象设置：标题／正文／强调字体、配色、字号、行距、对齐、页脚／页码、图例和表格样式。保留局部语义强调；字体缺失采用已验证替代并提示。中文、英文、混合长词／URL、RTL等按支持矩阵处理，未测试语言明确拒绝正式兼容承诺。

布局算法先按模板容量选择，测量字体／换行，检查安全边界与形状交叠；超限优先分栏／分页／建议缩减，字体不低于模板min_font。空表／长标签／负值／多series／极端量级有明确规则，不通过截掉文字解决。页码默认封面是否计数可配置，源引用与备注在安全区域；不能遮挡内容。

## 5. 已有文稿整理边界

Inspect返回slide_id、shape_id、type、位置／大小、master/layout引用、文本run／字体、表格／图表、group、媒体／动画／备注。修改Plan绑定source hash＋shape id＋expected text／property，避免位置猜测。首版受控改字体／配色／页脚，文本内容不改；如需文案改写单独列operation与来源／审核。

宏、OLE、外部链接、签名、复杂插件、不能保留的SmartArt／媒体／动画进入unsupported清单；默认不编辑，不能让python-pptx另存后悄悄损坏对象。标准group／现有图表样式是否可编辑先用黄金样本验证，不通过则保留原对象或拒绝整个操作，并说明影响范围。

## 6. API、页面与恢复

POST /api/v1/templates/ppt/inspect（asset ID）、POST /templates（管理员manifest）、POST /templates/:id/versions、POST /templates/:version/validate；所有修改有权限／审计且模板版本immutable。

POST /workbench/plans/presentation（目标＋sources＋template＋mode）、GET/PATCH /plans/:id（revision）、POST /plans/:id/confirm、POST /plans/:id/execute；执行复用v4任务状态。参数改动使确认失效，idempotency同键换参409；生成失败或取消保留计划，不登记半套幻灯片为正式成果。

/office中PPT制作向导：用途／模板→材料→大纲→版式预览→结果；/templates维护版本／验证范围；SlideOutline.tsx、TemplatePicker.tsx、SlidePreview.tsx、StyleOptions.tsx、PresentationIssues.tsx。预览可看每页PNG/PDF，编辑对象在下载PPT中操作；网页预览不冒充PowerPoint编辑器。

每阶段checkpoint为资料版本、大纲版本、模板版本、布局计划、生成manifest、验证；resume不重调已冻结模型步骤或丢失修改。使用attempt输出目录；fencing保护提交，取消终止job后记录中止，输出hash与Office验证绑定。

## 7. 逐文件实施

Python：app/workbench/ppt/contracts.py、inspect.py、templates.py、outline.py、layout.py、text.py、tables.py、charts.py、style.py、render.py、validate.py、workflow.py。contracts定义计划与对象；inspect识别风险；layout只接受模板能力；validate查对象／数据／几何／render证据。

Nest：modules/templates/{templates.controller,templates.service,dto}.ts；Prisma migration新增模板表，enable-rls.ts／角色权限／审计同步；plans controller签名代理执行服务。Next：components/presentation上述组件、/templates/page.tsx、/office页面入口；types/presentation.ts镜像公开合同，不暴露内部storage_key。

测试：tests/test_ppt_template.py、test_ppt_layout.py、test_ppt_native_chart.py、test_ppt_style_preservation.py；office_compat中的ppt case；权限／ID冲突和资源限制用例。

## 8. 验收

PPT-01中英混排长标题／长段落；02缺字体与授权图像；03空数据／负值／量级差图表；04图表数据与Excel真实指标一致且两套件能编辑；05母版／页脚／页码统一；06分页不丢内容；07备注／来源；08保存往返无修复／丢对象；09有宏／插件／签名／外链拒绝；10计划revision／输入hash冲突；11取消／崩溃恢复；12跨组织模板／成果拒绝。

完成标准：支持布局无溢出／遮挡，图表和表格数值核对通过，两环境编辑／放映／保存通过；版式自动检查＋人工样本review均有证据。高级动画和任意旧稿编辑以独立支持矩阵扩展，不用一份演示成功推断全兼容。
