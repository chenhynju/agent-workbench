# Google Calendar 获取凭据与授权配置

更新：2026-10-13。完整步骤、配置项、会前邮件提醒、实际收件验收与排错已整理到 [日历与邮件提醒手册](CALENDAR_EMAIL_REMINDER_SETUP.zh-CN.md)。

本项目私人日历需要 Web OAuth Client ID/Secret 与本人授权，不使用 API Key 代替登录。CALENDAR_ENCRYPTION_KEY 是独立32字节随机值的base64编码，不是Google API Key；本版已移除旧文档中的混淆值，已有生产加密密钥保持原样。

生产配置保存在 /opt/agent-workbench/shared/.env.production，本地在 console/apps/api/.env；Client ID/Secret 和token不写入此文档。之前登记的本地回调 http://127.0.0.1:3100/api/v1/calendar/google/callback 仍适用，须与本地Web客户端及环境配置完全一致。

原先用户补充的OAuth客户端资料已移入私有配置；原本本地Client ID/Secret说明不在文档复印。本版邮件提醒由Google Calendar发送到所授权账户，参加人邀请和会前提醒分别验收。

portfolio-site 的 /cms/calendar 是待办日历与其提醒实现；本项目使用Google Calendar事件和本人email overrides，不能将两者的认证、收件范围和后台机制混用。
