# 日历与会前邮件提醒：配置、使用和验收手册

日期：2026-10-13。适用入口：https://agent.purelamp.uk/calendar 。提醒字段随本轮办公版本发布，实际部署和收件证据见[办公收尾报告](OFFICE_COMPLETION_REPORT.zh-CN.md)。本文是配置手册，不把配置完成等同邮件已收到。

## 1. 这项功能如何工作

### 用户当前应做的步骤

上次验收配置已加载，但本人connected=false，用户确认网络无法访问Google；没有创建测试会议或发送测试邮件。先使用可正常访问Google的网络或设备，在同一个浏览器中确认能打开accounts.google.com和calendar.google.com并登录目标账户。迁移本站前端到腾讯云或多填一个API Key不能解决本人浏览器到Google的网络问题。

随后从https://agent.purelamp.uk/calendar重新开始连接：本站登录owner@agent.purelamp.uk，选“开发组”，点击连接Google Calendar，亲自选择目标Google账号完成授权，返回本站应显示“已连接你的日历”。不要把旧OAuth链接或授权码转发给开发者；换设备时在新设备重新登录本站并从连接按钮开始。

若Google提示测试用户限制，管理员在同一OAuth项目的Audience/Test users加入所选Google邮箱；若提示redirect_uri_mismatch，核对下面的精确生产回调地址。网络连通和OAuth配置错误是两类问题，记录页面错误文本即可，不提供密码、授权码或token。

连接成功后第一次测试不填参加人：会议开始设在10分钟以后，提前5分钟邮件提醒，明确确认创建。打开Google事件核对Email及5分钟，关闭本站页面，在所授权Google账户的邮箱中检查唯一测试标题，包括垃圾箱/过滤规则。邮件提醒是个人设置，不是给owner平台邮箱或所有参加人的群发；看到创建回执或收到邀请邮件都不能算会前提醒实收通过。

如果工作场景长期无法访问Google，下一阶段可以做本站独立会议和邮件调度：配置SMTP或邮件服务、持久队列、幂等发送、失败重试及投递状态。此方案无需Google OAuth，但需开发并独立验收，目前不是已上线能力。独立发邮件也不能自动等同Google日历同步。

本站替已授权用户在Google primary日历创建会议，并写入本人的会前email提醒。到提醒时刻由Google Calendar发送邮件，不依赖本站浏览器保持打开，也不依赖本站SMTP/Resend定时任务。

| 功能 | 触发时刻 | 收件对象 | 本版范围 |
| --- | --- | --- | --- |
| 参加人邀请 | 会议创建/变更时 | 明确填写的参加人 | 现有sendUpdates流程，不表示对方已接受 |
| 会前邮件提醒 | 开始时间减去提前分钟数 | 当前授权Google日历账户 | 新增email override，不能替参加人设置个人提醒 |
| 平台任意邮箱通知/每日汇总 | 自定义任务 | 自定义收件人 | 当前未提供，不能把邀请或本人提醒当此服务 |

私人日历需要OAuth；Google API Key不能代替授权。本人的日历提醒与其他参加人的个人设置相互独立。[Google提醒和通知说明](https://developers.google.com/workspace/calendar/api/concepts/reminders)

## 2. 管理员一次性准备Google项目

1. 登录[Google Cloud Console](https://console.cloud.google.com/)，创建/选择专用Agent Workbench项目，记下项目ID。
2. 进入API和服务→库，搜索Google Calendar API并启用。确认OAuth客户端和API处在同一项目。
3. 进入Google Auth Platform→Branding：填写应用名、支持邮箱和开发者联系邮箱，按界面要求登记域名purelamp.uk及公开政策链接。
4. Audience：个人试用选External/Testing，将实际连接日历的Google账户加到Test users。公司内部应用是否可以Internal取决于Workspace组织，普通个人账号不能假定有该选项。
5. Data Access添加：`https://www.googleapis.com/auth/calendar.events`、`https://www.googleapis.com/auth/calendar.freebusy`。本人提醒使用events权限，不另申请Gmail发信权限。
6. Clients→Create client：选Web application。不要选Desktop client或把API Key当client secret。
7. Authorized redirect URIs添加精确地址：`https://agent.purelamp.uk/api/v1/calendar/google/callback`。协议、域名、端口、路径必须匹配，不能多末尾斜杠。
8. 本地开发另登记`http://127.0.0.1:3100/api/v1/calendar/google/callback`，本地后端redirect配置也必须改成该地址，不能与localhost或另一端口混用。
9. 保存Client ID/Secret到私有环境配置，不写进源码、Markdown、截图、聊天或NEXT_PUBLIC变量。

以上流程依据[Google Web服务器OAuth](https://developers.google.com/identity/protocols/oauth2/web-server)。Google控制台菜单可能随产品界面调整，以同项目、Web客户端和精确回调这三个条件为准。

## 3. 配置文件项及加密密钥

生产：`/opt/agent-workbench/shared/.env.production`；开发：`D:\appspace\agent-workbench\console\apps\api\.env`。

```dotenv
CALENDAR_GOOGLE_CLIENT_ID=填写Web客户端ID
CALENDAR_GOOGLE_CLIENT_SECRET=填写Web客户端Secret
CALENDAR_GOOGLE_REDIRECT_URI=https://agent.purelamp.uk/api/v1/calendar/google/callback
CALENDAR_ENCRYPTION_KEY=填写32字节随机值的base64编码
WEB_URL=https://agent.purelamp.uk
APP_URL=https://agent.purelamp.uk
```

CALENDAR_ENCRYPTION_KEY是本站加密access/refresh token的AES-GCM密钥，不是Google提供的API Key或Client Secret。新环境首次配置可在自己的终端生成：

```powershell
python -c "import base64,secrets; print(base64.b64encode(secrets.token_bytes(32)).decode())"
```

把输出保存到私有配置，备份并限制访问。已有环境不要重新生成或覆盖，否则现有连接无法解密，需要重新授权。原手册中出现过把API Key填在此项的混淆示例，现已移除；本轮不轮换已有生产加密密钥。后端会检查解码后长度确为32字节。

无须设置GOOGLE_CALENDAR_API_KEY、SMTP_HOST或邮件服务key来启用本人的Google会前提醒。若另做公开日历API Key：Cloud Console→API和服务→凭据→创建凭据→API Key，限制为Calendar API并限制调用来源；该key不参与本项目私人日历创建/提醒授权。

## 4. 生效和健康核对

私有配置加载到console-api容器后才生效，修改环境文件不会自动修改正在运行的容器。由发布人员在已验证release目录重建/重建容器；不能运行seed或更改现有账户来“刷新配置”。本轮发布脚本会保留已有OAuth配置。

确认：登录本站正确组织→/calendar显示“尚未连接，点击授权”（配置有效）或“已连接你的日历”。OAuth未配置表示缺Client字段或加密密钥无效；configured=true不代表本人已授权。

经登录接口`GET /api/v1/calendar/status`可核对configured/connected。不要打印token、cookie、环境文件或展开完整docker compose配置。查看错误时只记录HTTP状态、request/event ID及脱敏错误。

## 5. 每个用户亲自授权

1. 在本站登录有agent:create权限的账户，确认组织正确。
2. 点击连接Google Calendar，选择要接收提醒的Google账户，核对应用名称和申请权限，亲自完成授权。
3. 返回本站后必须显示已连接；若跳回失败，按第10节查原因。
4. 已授权账户的primary日历是本版目标；平台登录邮箱与Google邮箱可以不同，提醒发到所选Google账户。不要假定发到owner@agent.purelamp.uk。
5. 读取未来七天事件，核对时区/已知事件，确保接的是目标账户。

Google同意页和账户认证由本人操作，开发者不能代替。External/Testing的refresh token通常有7天有效限制（非仅基础身份scope），长期开放前按Google要求处理Publishing status与验证，不把测试授权当长期稳定凭据。[Google令牌失效规则](https://developers.google.com/identity/protocols/oauth2#expiration)

## 6. 创建确有会前提醒的会议

1. 整理草稿或手工填标题、开始/结束时间、参加人邮箱。第一次验收不填参加人，避免发送他人邀请。
2. 核对页面显示的IANA时区，例如Asia/Shanghai；时间输入按浏览器本地时区解释并提交明确ISO时刻。
3. 勾选“会前邮件提醒本人”，填提前分钟数。本版接受整数1..40320；Google允许0..40320，本版不开放0以减少“刚创建就已到提醒时刻”的歧义。[Google事件提醒字段](https://developers.google.com/workspace/calendar/api/v3/reference/events)
4. 保证当前时刻早于`开始－提前分钟数`。若提醒时刻已过去，系统拒绝，不宣称会补发。
5. 勾选核对确认，再点击创建。变更提醒参数后必须重新确认。
6. 返回真实event ID、Google链接、核对后的提醒时刻和接收账户；打开Google事件，通知项应为“电子邮件，提前X分钟”。
7. 浏览器可关闭；等待Google发送。收件箱实收到邮件才算交付链路通过。API回执只证明提醒规则已写入，不证明投递成功。

提醒关闭时提交`useDefault=false,overrides=[]`，本事件不沿用Google默认提醒；不会出现界面说关闭而后台默认仍发。提醒开启时提交：

```json
{"reminders":{"useDefault":false,"overrides":[{"method":"email","minutes":15}]}}
```

该提醒是授权用户的私有配置。参加人收到邀请后，是否接收自己的会前邮件由其Google日历设置决定；本站不承诺全体参加人均会收到同样提醒。[提醒覆盖规则](https://developers.google.com/workspace/calendar/api/concepts/reminders)

## 7. Google侧核对方法

打开Google Calendar→该测试事件→编辑→通知，核对通知类型为Email而非仅Notification/popup，分钟数与本站一致。需要手工调整时，在Google事件中修改并保存；已更改的Google值以后以供应商查询回执为准。

若希望为手工创建事件设默认提醒：Settings→Settings for my calendars→目标日历→Event notifications→Email及提前时间。本站本次事件采用override，因此默认规则不是启用本站本人提醒的前置条件。桌面弹窗需要浏览器通知权限，邮件提醒与弹窗不是同一机制。[Google通知设置帮助](https://support.google.com/calendar/answer/37242)

## 8. 一次实际收件验收

仅在本人明确授权后执行：创建标题带唯一测试编号的会议，开始在10分钟之后，提前5分钟邮件提醒，持续10分钟，无参加人。记录创建时间/时区、event ID、Google回执override、期望提醒时刻、接收邮箱（报告公开时脱敏）。

测试人员到期检查收件箱、所有邮件/垃圾箱，搜索唯一标题；记录邮件实际接收时间、主题/发送方和脱敏截图。关闭网页再检查，可排除把网页弹窗误当后台邮件。允许供应商/邮件系统正常投递延迟，记录实际延迟，不编造“秒级准时”。

重复同requestId及同参数只核对原事件，不新增；同ID改提醒分钟数返回冲突。遇unknown先点击核对结果或打开Google事件，不能用新requestId盲目补建。本站当前未提供改期/删除入口；测试结束由本人按自己的需要在Google中处理测试事件。

## 9. 验收矩阵

| 项目 | 通过标志 |
| --- | --- |
| 配置 | Web客户端/Calendar API/redirect/32字节加密key正确，后端重载成功 |
| 本人授权 | connected=true，授权账户与目标日历相符，事件可读取 |
| 创建 | 真实event ID，无参加人的专用测试事件只有一条 |
| 提醒写入 | Google回读useDefault=false、email方法及分钟数正确 |
| 定时投递 | 本人邮箱实际收到唯一测试主题，时间有记录 |
| 边界 | 过期/撤权/过去提醒/非法分钟/重复确认不误发、不重复建 |

只通过前四项，结论应为“提醒已排入Google，实际收件待验收”；五项均有证据才称本人的定时邮件链路通过。其他账号/参加人/企业邮箱/周期任务不自动继承此次通过。

## 10. 排错表

| 现象 | 检查与处理 |
| --- | --- |
| redirect_uri_mismatch | 同一Cloud项目、Web客户端、精确URI；不要混localhost/127.0.0.1或漏端口 |
| access_denied或测试用户限制 | Audience/Test users加入实际Google账户，确认公司Workspace管理员策略 |
| OAuth state/浏览器校验失败 | 从本站当前登录会话重新点连接，别复制旧授权链接到另一浏览器；授权有效窗口10分钟 |
| 已填配置仍显示未配置 | 容器是否重建；key是否base64解码32字节；不能填Google API Key当加密密钥 |
| 已连接但查询失败 | scope、token有效期、撤权、同一组织/用户连接；重新授权，不修改加密key |
| 提醒时间已过去 | 延后会议开始或减少提前分钟数，检查浏览器/Google时区 |
| 已收到邀请但没会前提醒 | 检查本人事件email override；邀请邮件不代表设了reminder；参加人需自己设置 |
| Google有email规则但没收件 | 核对接收Google账户、触发时刻/时区、邮箱过滤/垃圾箱及企业邮件策略，保留event ID给管理员排查；不要重复建事件 |
| API status unknown | 核对现有event ID，不能自动再发；供应商恢复后继续reconcile |
| 断开本站连接 | 删除本站token不等于取消已在Google中的事件/提醒；原事件由本人在Google中管理 |

本版不是完整邮件调度平台，也不提供任意邮箱、周期邮件和邮件送达追踪后台。后续若做平台独立通知，应另建持久队列、去重/重试/收件策略和投递状态，不能用Google事件邀请来冒充。
