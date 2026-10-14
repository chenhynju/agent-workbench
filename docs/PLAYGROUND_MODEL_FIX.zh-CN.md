# Playground 模型选择修复

日期：2026-10-13。

## 问题与原因

生产浏览器复现：新建会话的模型列表为空，创建按钮禁用。部署前生产只读检查 ai_provider=0、ai_model=0，Console MODEL_KEY 未注入。

办公工作台使用执行服务的 MODEL_* 配置，Playground 使用 Console 的全局供应商／模型目录。原生产初始化只创建权限目录，因此办公模型可用不等于 Playground 已配置。

## 修复

- compose.backend.yaml 将现有 MODEL_KEY 注入 Console；密钥只在服务器环境配置，不入目录、不返回前端。
- scripts/sync-playground-model.ts 将现有默认模型名称、端点、价格和文本预算幂等登记为 runtime-default 供应商，envKey=MODEL_KEY。校验HTTPS、host白名单和价格；不创建用户，不覆盖密码，不灌入演示数据。
- 生产迁移流程增加该同步步骤。独立部署本次只运行模型同步，不重新初始化用户。
- /models 只返回已有服务端密钥的启用模型；创建会话时再次检查可用性。
- 新建会话弹窗增加加载、无可用模型、重新加载、目录错误及创建错误状态。

支持的上下文／输出预算由 MODEL_CONTEXT_WINDOW（默认32768）、MODEL_MAX_OUTPUT_TOKENS（默认4096）配置。它们是应用限制，不代表模型厂商的最大能力。

## 验证

- pnpm lint：通过。
- pnpm test：7项通过，包含可用模型过滤、未配置模型拒绝，以及既有请求失效、权限和模型响应回归。
- pnpm --filter @llm-console/web build：通过。
- 首轮沙箱执行阻止本机HTTP测试和.next写入；在正常本机权限下重跑上述测试和构建通过，不把受限环境失败算业务成功。

线上验证：

- Vercel生产部署 dpl_2tKgCraQiwjzivwxDo6VSLYW1YAb 已Ready并绑定 agent.purelamp.uk。
- 管理员 /models 返回 deepseek-flash，/chat/sessions 返回200。
- 审核账号模型目录可读，但 /chat/sessions 返回403，与其现有角色权限一致；没有扩大权限。
- 浏览器实际选择模型、创建会话、发送合成连通性消息后，收到“Playground 模型调用成功。”；页面显示成功、约1.0秒、输入47／输出43 tokens。
- 验收截图：data/playground-acceptance/playground-success.png。
- 更新后Console已运行；原执行API、两个Worker、数据库及同机docsage服务保持运行。

## 部署与回退

本次Console源目录：/opt/agent-workbench/releases/20261013-playground1；执行服务和两个Worker保持原office1版本。没有切换DNS或部署腾讯云前端。

脚本：scripts/deploy-playground-fix.py。前端沿用原Vercel项目；后端只构建Console镜像、同步模型目录、更新console-api。

回退需使用保存的上一版Console镜像及前端部署；模型新增记录可以保留，不删除已有会话的模型引用。恢复旧配置会再次导致默认聊天密钥不可用，需同时保留MODEL_KEY注入或明确关闭Playground入口。
