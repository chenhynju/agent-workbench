/**
 * 为所有租户表启用并强制 PostgreSQL 行级安全（RLS）。
 *
 * 设计：
 *  - ENABLE + FORCE：即使是表 owner（Prisma 连接账号）也受策略约束。
 *  - 普通租户表：organization_id 必须等于事务 GUC app.current_org_id（缺失即拒绝，fail-closed）。
 *  - ai_chat_message：自身无 organization_id，跟随父会话 ai_chat_session 的组织隔离。
 *  - org_membership：额外放行“我自己”的成员关系（user_id = app.current_user_id）。
 *  - org_organization：放行当前组织，或“我所属的组织”。
 *  - sys_role：放行当前组织角色，或模板角色（organization_id IS NULL 且 app.role_templates=on）。
 *  - ai_provider / ai_model：平台全局字典，不做 RLS（仅靠表级 GRANT 控制）。
 *
 * 用法（在 migrate/db push、seed 之后执行）：npx ts-node --transpile-only scripts/enable-rls.ts
 * 幂等：先 DROP POLICY IF EXISTS 再重建。
 */
import { PrismaClient } from '@prisma/client';

import 'dotenv/config';

// 标准租户表：仅按 organization_id 隔离
const STANDARD_TABLES = ['ai_api_key', 'ai_chat_session', 'ai_usage_record'];

const STANDARD_POLICY = `
    organization_id = NULLIF(current_setting('app.current_org_id', true), '')::text
`;

async function applyPolicy(
  prisma: PrismaClient,
  table: string,
  policy: string,
  check: string = policy,
  policyName = `${table}_tenant_iso`,
) {
  await prisma.$executeRawUnsafe(`ALTER TABLE "${table}" ENABLE ROW LEVEL SECURITY`);
  await prisma.$executeRawUnsafe(`ALTER TABLE "${table}" FORCE ROW LEVEL SECURITY`);
  await prisma.$executeRawUnsafe(`DROP POLICY IF EXISTS "${policyName}" ON "${table}"`);
  await prisma.$executeRawUnsafe(`
    CREATE POLICY "${policyName}" ON "${table}"
      USING (${policy})
      WITH CHECK (${check})
  `);
}

export async function enableRls(prisma: PrismaClient) {
  for (const table of ['wb_calendar_connection','wb_calendar_action']) {
    await applyPolicy(prisma, table, `${STANDARD_POLICY} AND user_id = NULLIF(current_setting('app.current_user_id', true), '')::text`);
  }
  for (const t of STANDARD_TABLES) {
    await applyPolicy(prisma, t, STANDARD_POLICY);
    console.log('RLS enforced:', t);
  }

  await prisma.$executeRawUnsafe('DROP POLICY IF EXISTS "ai_api_key_hash_lookup" ON "ai_api_key"');
  await prisma.$executeRawUnsafe(`CREATE POLICY "ai_api_key_hash_lookup" ON "ai_api_key" FOR SELECT
    USING (key_hash = NULLIF(current_setting('app.api_key_hash', true), '')
      AND status = 'ACTIVE' AND (expires_at IS NULL OR expires_at > CURRENT_TIMESTAMP))`);

  // 审计日志：纯组织隔离
  await applyPolicy(prisma, 'sys_oper_log', STANDARD_POLICY);
  console.log('RLS enforced: sys_oper_log');

  // 聊天消息：跟随父会话的组织隔离（消息表本身无 organization_id）
  await applyPolicy(
    prisma,
    'ai_chat_message',
    `
      session_id IN (
        SELECT id FROM ai_chat_session
        WHERE organization_id = NULLIF(current_setting('app.current_org_id', true), '')::text
      )
    `,
    undefined,
    'ai_chat_message_tenant_iso',
  );
  console.log('RLS enforced: ai_chat_message');

  // 邀请：组织隔离 + 凭 token 哈希的受限查询（仅 SELECT）
  await applyPolicy(
    prisma,
    'org_invitation',
    `
        organization_id = NULLIF(current_setting('app.current_org_id', true), '')::text
        OR current_setting('app.invite_lookup', true) = 'on'
    `,
    `
        organization_id = NULLIF(current_setting('app.current_org_id', true), '')::text
    `,
    'org_invitation_iso',
  );
  console.log('RLS enforced: org_invitation');

  // 成员关系：组织隔离 + 本人可见
  await applyPolicy(
    prisma,
    'org_membership',
    `
        organization_id = NULLIF(current_setting('app.current_org_id', true), '')::text
        OR user_id = NULLIF(current_setting('app.current_user_id', true), '')::text
    `,
    `
        organization_id = NULLIF(current_setting('app.current_org_id', true), '')::text
    `,
    'org_membership_iso',
  );
  console.log('RLS enforced: org_membership');

  // 组织：当前组织 + 我所属的组织
  await applyPolicy(
    prisma,
    'org_organization',
    `
        id = NULLIF(current_setting('app.current_org_id', true), '')::text
        OR current_setting('app.create_org', true) = 'on'
        OR id IN (
          SELECT organization_id FROM org_membership
          WHERE user_id = NULLIF(current_setting('app.current_user_id', true), '')::text
        )
    `,
    `
        id = NULLIF(current_setting('app.current_org_id', true), '')::text
        OR current_setting('app.create_org', true) = 'on'
    `,
    'org_organization_iso',
  );
  console.log('RLS enforced: org_organization');

  // 角色：组织角色 + 模板角色 + 本人所属组织的角色（供 /users/me 跨组织读取）
  await applyPolicy(
    prisma,
    'sys_role',
    `
        organization_id = NULLIF(current_setting('app.current_org_id', true), '')::text
        OR (
          organization_id IS NULL
          AND current_setting('app.role_templates', true) = 'on'
        )
        OR organization_id IN (
          SELECT organization_id FROM org_membership
          WHERE user_id = NULLIF(current_setting('app.current_user_id', true), '')::text
            AND status = 'ACTIVE'
        )
    `,
    `
        organization_id = NULLIF(current_setting('app.current_org_id', true), '')::text
    `,
    'sys_role_iso',
  );
  console.log('RLS enforced: sys_role');

  // 邮箱验证凭证：仅本人；凭 token 校验时开放受限 SELECT
  await applyPolicy(
    prisma,
    'sys_email_verification_token',
    `
        user_id = NULLIF(current_setting('app.current_user_id', true), '')::text
        OR current_setting('app.email_verify_lookup', true) = 'on'
    `,
    `
        user_id = NULLIF(current_setting('app.current_user_id', true), '')::text
    `,
    'sys_email_verification_token_iso',
  );
  console.log('RLS enforced: sys_email_verification_token');

  // 密码重置凭证：仅本人；凭 token 校验时开放受限 SELECT
  await applyPolicy(
    prisma,
    'sys_password_reset_token',
    `
        user_id = NULLIF(current_setting('app.current_user_id', true), '')::text
        OR current_setting('app.password_reset_lookup', true) = 'on'
    `,
    `
        user_id = NULLIF(current_setting('app.current_user_id', true), '')::text
    `,
    'sys_password_reset_token_iso',
  );
  console.log('RLS enforced: sys_password_reset_token');

  /* ---------- 关联表：跟随主实体的可见性 ---------- */
  const joinPolicies: Array<[string, string]> = [
    // 成员-角色：当前组织成员关系，或本人的成员关系
    [
      'org_membership_role',
      `membership_id IN (
        SELECT id FROM org_membership
        WHERE organization_id = NULLIF(current_setting('app.current_org_id', true), '')::text
           OR user_id = NULLIF(current_setting('app.current_user_id', true), '')::text
      )`,
    ],
    // 角色-菜单：跟随角色（组织角色或模板角色）
    [
      'sys_role_menu',
      `role_id IN (
        SELECT id FROM sys_role
        WHERE organization_id = NULLIF(current_setting('app.current_org_id', true), '')::text
           OR (organization_id IS NULL AND current_setting('app.role_templates', true) = 'on')
      )`,
    ],
    // OAuth 账号：仅本人
    [
      'sys_user_oauth',
      `user_id = NULLIF(current_setting('app.current_user_id', true), '')::text`,
    ],
  ];

  for (const [table, expr] of joinPolicies) {
    await applyPolicy(prisma, table, expr, expr, `${table}_iso`);
    console.log('RLS enforced:', table);
  }

  console.log('\nAll tenant tables are now protected by RLS.');
}

if (require.main === module) {
  const prisma = new PrismaClient({
    datasources: { db: { url: process.env.DATABASE_ADMIN_URL ?? process.env.DATABASE_URL } },
  });
  enableRls(prisma)
    .then(() => prisma.$disconnect())
    .catch(async (e) => {
      console.error(e);
      await prisma.$disconnect();
      process.exit(1);
    });
}
