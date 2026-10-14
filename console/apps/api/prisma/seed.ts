/**
 * LLM Console 合成数据种子。
 * 顺序：prisma migrate dev/db push → 本脚本（此时 RLS 尚未启用）→ scripts/enable-rls.ts
 *
 * 内容：
 *  - 全局菜单模板（DIR/MENU/BUTTON + perms）
 *  - 模板角色 OWNER/ADMIN/MEMBER/GUEST（organizationId=null）
 *  - 供应商 / 模型字典（OpenAI 兼容协议，真实密钥从服务端环境变量读取）
 *  - 两组织、成员、API Key、Playground 会话消息、Token 用量流水、邀请
 */
import { PrismaClient } from '@prisma/client';
import * as bcrypt from 'bcryptjs';
import { createHash } from 'crypto';
import { ProvisioningService } from '../src/modules/provisioning/provisioning.service';

import 'dotenv/config';
import { MENUS, ROLES } from './catalog';

const prisma = new PrismaClient({
  datasources: { db: { url: process.env.DATABASE_ADMIN_URL ?? process.env.DATABASE_URL } },
});
const provisioning = new ProvisioningService();
const PASSWORD = '12345678';

// ==================== 菜单模板 ====================
// ==================== 供应商 / 模型字典 ====================
// 单价单位：美元 / 百万 token；密钥值不入库，envKey 指向服务端环境变量
const PROVIDERS = [
  {
    slug: 'openai',
    name: 'OpenAI',
    baseUrl: 'https://api.openai.com/v1',
    envKey: 'OPENAI_API_KEY',
    sort: 10,
    models: [
      { slug: 'gpt-4o', name: 'GPT-4o', contextWindow: 128000, maxOutputTokens: 16384, priceIn: 2.5, priceOut: 10, sort: 10 },
      { slug: 'gpt-4o-mini', name: 'GPT-4o mini', contextWindow: 128000, maxOutputTokens: 16384, priceIn: 0.15, priceOut: 0.6, sort: 11 },
    ],
  },
  {
    slug: 'deepseek',
    name: 'DeepSeek',
    baseUrl: 'https://api.deepseek.com/v1',
    envKey: 'DEEPSEEK_API_KEY',
    sort: 20,
    models: [
      { slug: 'deepseek-chat', name: 'DeepSeek V3', contextWindow: 64000, maxOutputTokens: 8192, priceIn: 0.27, priceOut: 1.1, sort: 20 },
      { slug: 'deepseek-reasoner', name: 'DeepSeek R1', contextWindow: 64000, maxOutputTokens: 8192, priceIn: 0.55, priceOut: 2.19, sort: 21 },
    ],
  },
  {
    slug: 'groq',
    name: 'Groq',
    baseUrl: 'https://api.groq.com/openai/v1',
    envKey: 'GROQ_API_KEY',
    sort: 30,
    models: [
      { slug: 'llama-3.3-70b-versatile', name: 'Llama 3.3 70B', contextWindow: 128000, maxOutputTokens: 32768, priceIn: 0.59, priceOut: 0.79, sort: 30 },
      { slug: 'llama-3.1-8b-instant', name: 'Llama 3.1 8B', contextWindow: 128000, maxOutputTokens: 8192, priceIn: 0.05, priceOut: 0.08, sort: 31 },
    ],
  },
];

// 演示 Key 明文（sha256 入库）；真实环境请通过控制台创建
const DEMO_KEYS = {
  acme: 'sk-llm-demo-acme-0001-00000000000000000000',
  acmeRevoked: 'sk-llm-demo-acme-0002-revoked000000000000000',
  globex: 'sk-llm-demo-globex-0001-000000000000000000',
};

function hashKey(plain: string) {
  return createHash('sha256').update(plain).digest('hex');
}

async function main() {
  console.log('→ 清空全部业务表 ...');
  await prisma.$executeRawUnsafe(`
    TRUNCATE TABLE
      wb_calendar_action, wb_calendar_connection, sys_user_oauth, ai_usage_record, ai_chat_message, ai_chat_session,
      ai_api_key, ai_model, ai_provider,
      org_membership_role, org_membership, sys_role_menu, sys_role, sys_menu,
      org_invitation, sys_email_verification_token, sys_password_reset_token,
      sys_oper_log, sys_outbox, org_organization, sys_user
    RESTART IDENTITY CASCADE
  `);

  console.log('→ 写入全局菜单模板 ...');
  await prisma.menu.createMany({
    data: MENUS.map((m) => ({
      id: m.id,
      parentId: m.parentId,
      name: m.name,
      type: m.type,
      orderNum: m.orderNum,
      path: m.path ?? null,
      perms: m.perms ?? null,
      icon: m.icon ?? '#',
    })),
  });

  console.log('→ 写入模板角色 ...');
  for (const r of ROLES) {
    await prisma.role.create({
      data: {
        organizationId: null,
        name: r.name,
        key: r.key,
        sort: r.sort,
        dataScope: r.dataScope,
        status: 'NORMAL',
        remark: r.remark,
        menus: { create: r.menuIds.map((menuId) => ({ menuId })) },
      },
    });
  }

  console.log('→ 写入供应商 / 模型字典 ...');
  for (const p of PROVIDERS) {
    await prisma.aiProvider.create({
      data: {
        slug: p.slug,
        name: p.name,
        protocol: 'OPENAI',
        baseUrl: p.baseUrl,
        envKey: p.envKey,
        sort: p.sort,
        status: 'NORMAL',
        models: {
          create: p.models.map((m) => ({
            slug: m.slug,
            name: m.name,
            contextWindow: m.contextWindow,
            maxOutputTokens: m.maxOutputTokens,
            pricePerMTokIn: m.priceIn,
            pricePerMTokOut: m.priceOut,
            sort: m.sort,
            status: 'NORMAL',
          })),
        },
      },
    });
  }
  const models = await prisma.aiModel.findMany({ include: { provider: true } });
  const modelBySlug = new Map(models.map((m) => [m.slug, m]));

  console.log('→ 写入用户 ...');
  const hash = await bcrypt.hash(PASSWORD, 10);
  const users = await Promise.all(
    [
      { email: 'owner@acme.dev', name: '陈知微' },
      { email: 'admin@acme.dev', name: '柯博文' },
      { email: 'member@acme.dev', name: '陆小鹿' },
      { email: 'owner@globex.dev', name: '高行远' },
      { email: 'guest@globex.dev', name: '夏知秋' },
      { email: 'platform@workbench.test', name: '平台超管', isPlatformAdmin: true },
      { email: 'reviewer@acme.dev', name: '报告审批者' },
    ].map((u) =>
      prisma.user.create({
        data: {
          email: u.email,
          name: u.name,
          passwordHash: hash,
          emailVerifiedAt: new Date(),
          isPlatformAdmin: u.isPlatformAdmin ?? false,
        },
      }),
    ),
  );
  const [acmeOwner, acmeAdmin, acmeMember, globexOwner, globexGuest, platformAdmin, acmeReviewer] = users;

  console.log('→ 写入两组织 / Key / 会话 / 用量 ...');
  await prisma.$transaction(async (tx) => {
    // ---------- Acme ----------
    const acme = await tx.organization.create({
      data: {
        name: 'Acme AI 实验室',
        slug: 'acme',
        status: 'ACTIVE',
        monthlyTokenQuota: 50_000_000n,
      },
    });
    const acmeRoles = await provisioning.cloneTemplateRoles(tx, acme.id);

    for (const [user, key] of [
      [acmeOwner, 'OWNER'],
      [acmeAdmin, 'ADMIN'],
      [acmeMember, 'MEMBER'],
      [acmeReviewer, 'REVIEWER'],
    ] as const) {
      const ms = await tx.membership.create({
        data: { organizationId: acme.id, userId: user.id, status: 'ACTIVE' },
      });
      await tx.membershipRole.create({
        data: { membershipId: ms.id, roleId: acmeRoles.get(key)! },
      });
    }

    await tx.apiKey.createMany({
      data: [
        {
          organizationId: acme.id,
          name: '官网客服机器人',
          keyPrefix: DEMO_KEYS.acme.slice(0, 16) + '…',
          keyHash: hashKey(DEMO_KEYS.acme),
          status: 'ACTIVE',
          createdById: acmeOwner.id,
          lastUsedAt: new Date(Date.now() - 2 * 3600e3),
        },
        {
          organizationId: acme.id,
          name: '旧版测试 Key',
          keyPrefix: DEMO_KEYS.acmeRevoked.slice(0, 16) + '…',
          keyHash: hashKey(DEMO_KEYS.acmeRevoked),
          status: 'REVOKED',
          createdById: acmeAdmin.id,
          revokedAt: new Date(Date.now() - 5 * 864e5),
        },
      ],
    });

    // 演示会话：两轮对话
    const gpt4o = modelBySlug.get('gpt-4o')!;
    const mini = modelBySlug.get('gpt-4o-mini')!;
    const session1 = await tx.chatSession.create({
      data: {
        organizationId: acme.id,
        userId: acmeOwner.id,
        title: 'RLS 策略怎么写',
        modelId: gpt4o.id,
        lastMessageAt: new Date(Date.now() - 3600e3),
      },
    });
    const turn1: Array<[string, string, number, number, number]> = [
      ['USER', 'PostgreSQL 的 RLS 策略中 FORCE 和 ENABLE 有什么区别？', 0, 0, 0],
      ['ASSISTANT', 'ENABLE ROW LEVEL SECURITY 后对表 owner 仍默认豁免；FORCE ROW LEVEL SECURITY 会让 owner 也受策略约束。多租户系统建议两者同时设置，避免超级角色绕过隔离。', 42, 380, 2100],
      ['USER', '能给一个按 organization_id 隔离的完整例子吗？', 0, 0, 0],
      ['ASSISTANT', '可以：CREATE POLICY tenant_isolation ON orders USING (organization_id = current_setting(\'app.current_org_id\')::uuid) WITH CHECK (...); 应用在事务开头 SET LOCAL app.current_org_id。', 430, 260, 3400],
    ];
    for (const [role, content, tin, tout, latency] of turn1) {
      await tx.chatMessage.create({
        data: {
          sessionId: session1.id,
          role: role as 'USER' | 'ASSISTANT',
          content,
          tokensIn: tin || null,
          tokensOut: tout || null,
          latencyMs: latency || null,
        },
      });
    }

    const session2 = await tx.chatSession.create({
      data: {
        organizationId: acme.id,
        userId: acmeAdmin.id,
        title: '邮件草稿润色',
        modelId: mini.id,
        lastMessageAt: new Date(Date.now() - 26 * 3600e3),
      },
    });
    await tx.chatMessage.createMany({
      data: [
        { sessionId: session2.id, role: 'USER', content: '帮我润色一封季度汇报邮件' },
        { sessionId: session2.id, role: 'ASSISTANT', content: '好的，请把草稿发给我，我会让语气更专业简洁，并给出三个版本。', tokensIn: 18, tokensOut: 96, latencyMs: 900 },
      ],
    });

    // 用量流水：近 10 天散布若干条，便于图表展示
    const usageSeed = [
      { model: 'gpt-4o', daysAgo: 0, tin: 520, tout: 1400 },
      { model: 'gpt-4o', daysAgo: 1, tin: 310, tout: 900 },
      { model: 'gpt-4o-mini', daysAgo: 1, tin: 2100, tout: 3200 },
      { model: 'gpt-4o-mini', daysAgo: 2, tin: 1800, tout: 2600 },
      { model: 'deepseek-chat', daysAgo: 3, tin: 900, tout: 1500 },
      { model: 'gpt-4o', daysAgo: 4, tin: 420, tout: 760 },
      { model: 'llama-3.3-70b-versatile', daysAgo: 6, tin: 1200, tout: 2100 },
      { model: 'gpt-4o-mini', daysAgo: 7, tin: 600, tout: 900 },
      { model: 'gpt-4o', daysAgo: 9, tin: 150, tout: 220 },
    ];
    for (const u of usageSeed) {
      const m = modelBySlug.get(u.model)!;
      const cost =
        (u.tin * Number(m.pricePerMTokIn) + u.tout * Number(m.pricePerMTokOut)) / 1_000_000;
      await tx.usageRecord.create({
        data: {
          organizationId: acme.id,
          userId: acmeOwner.id,
          sessionId: u.daysAgo === 0 ? session1.id : null,
          providerSlug: m.provider.slug,
          modelSlug: m.slug,
          tokensIn: u.tin,
          tokensOut: u.tout,
          cost,
          success: true,
          createdAt: new Date(Date.now() - u.daysAgo * 864e5),
        },
      });
    }
    // 一条失败调用（密钥缺失场景）
    await tx.usageRecord.create({
      data: {
        organizationId: acme.id,
        userId: acmeMember.id,
        providerSlug: 'openai',
        modelSlug: 'gpt-4o',
        tokensIn: 0,
        tokensOut: 0,
        success: false,
        createdAt: new Date(Date.now() - 3 * 3600e3),
      },
    });

    // 邀请：待接受 / 已过期 / 已撤销
    const invites: Array<{ email: string; roleKey: string; rawToken: string; status: 'PENDING' | 'REVOKED'; expiresAt: Date }> = [
      { email: 'newhire@acme.dev', roleKey: 'MEMBER', rawToken: 'raw-token-newhire-pending-0001', status: 'PENDING', expiresAt: new Date(Date.now() + 7 * 864e5) },
      { email: 'late@acme.dev', roleKey: 'GUEST', rawToken: 'raw-token-late-expired-0002', status: 'PENDING', expiresAt: new Date(Date.now() - 2 * 864e5) },
      { email: 'revoked@acme.dev', roleKey: 'GUEST', rawToken: 'raw-token-revoked-0003', status: 'REVOKED', expiresAt: new Date(Date.now() + 5 * 864e5) },
    ];
    for (const inv of invites) {
      await tx.invitation.create({
        data: {
          organizationId: acme.id,
          email: inv.email,
          roleId: acmeRoles.get(inv.roleKey)!,
          tokenHash: createHash('sha256').update(inv.rawToken).digest('hex'),
          expiresAt: inv.expiresAt,
          status: inv.status,
          invitedById: acmeOwner.id,
        },
      });
    }

    // ---------- Globex ----------
    const globex = await tx.organization.create({
      data: { name: 'Globex 智能客服', slug: 'globex', status: 'ACTIVE', monthlyTokenQuota: 5_000_000n },
    });
    const globexRoles = await provisioning.cloneTemplateRoles(tx, globex.id);
    for (const [user, key] of [
      [globexOwner, 'OWNER'],
      [globexGuest, 'GUEST'],
    ] as const) {
      const ms = await tx.membership.create({
        data: { organizationId: globex.id, userId: user.id, status: 'ACTIVE' },
      });
      await tx.membershipRole.create({
        data: { membershipId: ms.id, roleId: globexRoles.get(key)! },
      });
    }
    await tx.apiKey.create({
      data: {
        organizationId: globex.id,
        name: '生产环境',
        keyPrefix: DEMO_KEYS.globex.slice(0, 16) + '…',
        keyHash: hashKey(DEMO_KEYS.globex),
        status: 'ACTIVE',
        createdById: globexOwner.id,
      },
    });

    // ---------- 平台超管自有组织 ----------
    const platform = await tx.organization.create({
      data: { name: '平台运营空间', slug: 'platform', status: 'ACTIVE' },
    });
    const platformRoles = await provisioning.cloneTemplateRoles(tx, platform.id);
    const platformMs = await tx.membership.create({
      data: { organizationId: platform.id, userId: platformAdmin.id, status: 'ACTIVE' },
    });
    await tx.membershipRole.create({
      data: { membershipId: platformMs.id, roleId: platformRoles.get('OWNER')! },
    });
  });

  console.log('\n✅ seed 完成');
  console.log('────────────────────────────────────────────');
  console.log('账号（密码均为', PASSWORD, '）:');
  console.log('  Acme   owner@acme.dev / admin@acme.dev / member@acme.dev');
  console.log('  Globex owner@globex.dev / guest@globex.dev');
  console.log('  审批者 reviewer@acme.dev');
  console.log('  平台超管 platform@workbench.test');
  console.log('演示 API Key（仅种子环境可用，生产请自行创建）:');
  console.log('  ', DEMO_KEYS.acme);
  console.log('调用模型前需在 apps/api/.env 配置对应供应商密钥（OPENAI_API_KEY 等）');
  console.log('邀请原始 token（accept 时提交）:');
  console.log('  待接受: raw-token-newhire-pending-0001  (newhire@acme.dev)');
  console.log('  已过期: raw-token-late-expired-0002     (late@acme.dev)');
  console.log('  已撤销: raw-token-revoked-0003           (revoked@acme.dev)');
  console.log('────────────────────────────────────────────');
}

main()
  .catch((e) => {
    console.error(e);
    process.exit(1);
  })
  .finally(async () => {
    await prisma.$disconnect();
  });
