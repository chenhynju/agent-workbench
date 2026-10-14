# Kingsoft WPS与Microsoft Office双环境验收标准

日期：2026-10-13；状态：正式需求／后续发布门槛。覆盖现有Word与后续Excel／PPT。当前仅LibreOffice通过的成果属于预检查，不能标为满足本标准。

## 1. 环境锁定

默认设计目标为Windows桌面版：WPS文字／表格／演示与Microsoft Word／Excel／PowerPoint。建议Windows11 x64作为第一套验证机器基线；实际OS、WPS产品／区域／版本／build／授权功能、Microsoft版本／build／更新通道在首次验收前记录并锁定，目前未确认，不能声明兼容。Microsoft 365桌面版为候选主基线，Office2024或其他客户版本作为明确追加配置。

macOS／移动端／网页版本是扩展矩阵，不自动继承桌面通过。WPS／Office是否支持VBA、透视、数据连接等功能按具体版本／授权验证，厂商宣传兼容不能替代实际测试。宏仍是单独范围，不启用全局“信任所有宏”。

OfficeProfile字段：profile_id、engine(wps/microsoft)、modules、product_edition、version、build、update_channel、os_version、architecture、locale、timezone、font_inventory_hash、display_scale、licensed_features、tested_at。软件更新／字体变更使profile失效，关键回归重跑；文档以字体清单和授权为依据，无法安装指定字体时明确替代与版式影响。

## 2. 验收层级

L0包／结构／公式白名单／对象检查；L1服务端计算／重算／LibreOffice预览；L2 WPS真实功能与版式；L3 Microsoft真实功能与版式；L4双向保存往返。正式accepted必须L0–L4均满足支持范围。

“打开成功”不足：按用户场景编辑输入／文字／图表，执行重算／目录更新，另存副本、关闭重开；分别由两套软件导出PDF／截图，记录实际版本与操作。修改后的A副本在B中再打开，以及B副本在A中打开；不能覆盖原始成果。数值／对象／业务语义一致，排版不要求跨引擎像素完全相同，但不能丢页眉、错目录、遮挡、缺字或改变关键打印布局。

## 3. 三类文件用例

| 类型 | 功能与语义 | 版式与往返 |
| --- | --- | --- |
| Word | Heading导航、TOC跳转与页码、分节连续／重启、奇偶／首页页眉页脚、图片、表格、链接；更新域后核对 | 首／中／末页、长标题／表格跨页／中英字体；编辑文字后再次更新目录；两套软件保存后内容仍完整 |
| Excel | 函数、缓存与实际重算、日期／1900与1904系统、金额精度、筛选、表格扩展、原生图表、验证／条件格式 | 输入一行数据或改参数，检查约定范围更新；打印区域／分页／重复表头；保存重开无修复或静默丢对象 |
| PPT | 原生文字／表格／图表可编辑，图表数据工作簿对应真实值，母版／版式、备注、页码 | 两套软件放映及导出；修改文字／图表数据后保存重开；文本不溢出，字体替换可见，图表／图片／页脚不丢失 |

只有承诺“动态更新”的工作簿才要求范围增长；快照报表明确标快照。PivotTable不是pandas静态汇总；原生图表不是PNG。不能为满足兼容把公式／图表全部栅格化而仍称可编辑原生成果。微软专有高级特性若WPS失败，只能停留在单环境扩展能力，不能进入双环境基础方案。

## 4. 证据、状态与阻断

ValidationRun：id、tenant／owner、artifact_id／hash、profile_id、suite_version、case_id、steps、expected／actual、result(pass/fail/not_run/blocked)、reviewer、started／finished、evidence_ids。证据含两引擎导出／截图、重算数值、对象计数、保存后hash及异常。元数据中无密码／客户原文日志；证据与成果继承相同或更严格权限。

来源原文件、成果原件、各引擎另存副本独立保存。文件发生任何修改后，新hash不能继承旧验收。黄金模板按模板＋生成器＋profile＋suite版本验收；每个客户成果仍需内容／结构检查，不能借模板通过就宣称该具体文件已经双环境实测。提供“模板已验证”与“本文件已验证”两个标签。

接受策略：两个目标profile的必要case全部pass、无关键对象丢失／错误数据／修复提示／外链执行。not_run、blocked、单引擎pass或只有LibreOfficepass均为awaiting_compatibility。用户可下载标明状态的草稿；正式accepted必须通过。本次新标准下Word R1尚未双环境验收，不撤销其真实Linux测试证据，不将其改称正式兼容交付。

## 5. 边界样本与测试执行

起步每类至少10个固定样本，覆盖普通、长文本、中英文／缺字体、多节／多Sheet、空值／重复、日期／精度、复杂表格、图表和已有对象；数量是起步设计，不代表足以证明所有版本兼容。另有恶意包／外部资源／加密／宏／修订／保护的拒绝用例。

先人工执行锁定用例。自动化只在专用已授权Windows测试桌面运行，测试器只挂载本次样本，不操作用户正在使用的Office窗口；不能使用未授权常驻桌面机器人代替测试。无人值守Office自动化的支持、许可与稳定性要单独验证，不把COM调用直接放在Linux生产API或以系统服务身份运行Office。

拟定文件：tests/office_compat/cases/*.json、profiles/*.json、README.md；scripts/office_compat/{prepare_samples,collect_results,verify_manifest}.py；app/workbench/validation/office_policy.py；Console模块artifact-review与ValidationSummary.tsx。当前只创建本设计，不创建测试器或软件profile。

缺环境时记录blocked(environment_not_provisioned)，可继续服务端开发／预检查，但不能勾选WPS／Microsoft通过。不会要求用户在文档中填写账号密码。

## 6. 来源

[Microsoft浏览器与桌面工作簿差异](https://support.microsoft.com/en-us/excel/differences-between-using-a-workbook-in-the-browser-and-in-excel)说明环境不能等同。[WPS透视表教程](https://www.wps.com/academy/how-to-analyze-data-using-pivot-tables-in-wps-office-excel-quick-tutorials-1862890/)仅作为具体功能参考，非当前文件兼容证据。
