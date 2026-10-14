// Explicitly requested test account only. Password arrives through private stdin.
const { PrismaClient } = require('/workspace/apps/api/node_modules/@prisma/client');
const bcrypt = require('/workspace/apps/api/node_modules/bcryptjs');
const fs = require('node:fs');
const { randomUUID } = require('node:crypto');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
if (input.email !== 'test@agent.purelamp.uk' || !input.password) throw new Error('Unexpected test-account request');
const prisma = new PrismaClient();
(async () => {
  const existing = await prisma.user.findUnique({ where: { email: input.email }, select: { id: true, passwordHash: true } });
  if (existing) {
    if (!existing.passwordHash || !await bcrypt.compare(input.password, existing.passwordHash)) throw new Error('Existing account password differs; account not changed');
    console.log(JSON.stringify({ result: 'existing_matching_account', email: input.email }));
    return;
  }
  const passwordHash = await bcrypt.hash(input.password, 12);
  const created = await prisma.$transaction(async tx => {
    await tx.$executeRaw`SELECT set_config('app.create_org', 'on', true)`;
    await tx.$executeRaw`SELECT set_config('app.role_templates', 'on', true)`;
    const user = await tx.user.create({ data: { email: input.email, name: '测试账号', passwordHash, emailVerifiedAt: new Date() }, select: { id: true, email: true } });
    await tx.$executeRaw`SELECT set_config('app.current_user_id', ${user.id}, true)`;
    const org = await tx.organization.create({ data: { name: '独立测试工作区', slug: 'test-' + randomUUID(), monthlyTokenQuota: 50000n } });
    await tx.$executeRaw`SELECT set_config('app.current_org_id', ${org.id}, true)`;
    const role = await tx.role.create({ data: { organizationId: org.id, key: 'TESTER', name: '功能测试', dataScope: 'SELF' } });
    const permissions = ['agent:read','agent:create','playground:use','usage:read','dataset:read','dataset:create','experiment:read','experiment:create'];
    const menus = await tx.menu.findMany({ where: { OR: [{ perms: { in: permissions } }, { path: { in: ['/dashboard','/workbench','/office','/analytics','/calendar','/playground','/usage','/datasets'] } }] }, select: { id: true } });
    await tx.roleMenu.createMany({ data: menus.map(m => ({ roleId: role.id, menuId: m.id })), skipDuplicates: true });
    const member = await tx.membership.create({ data: { organizationId: org.id, userId: user.id, status: 'ACTIVE' } });
    await tx.membershipRole.create({ data: { membershipId: member.id, roleId: role.id } });
    await tx.operLog.create({ data: { organizationId: org.id, actorId: user.id, title: '管理员创建测试账号', businessType: 1, action: 'test-account:create', resourceType: 'User', resourceId: user.id, requestMethod: 'POST', ip: '127.0.0.1', status: 0, traceId: randomUUID(), afterValue: { workspace: org.name, role: 'TESTER' } } });
    return { email: user.email, workspace: org.name, quota: '50000', role: 'TESTER', menuCount: menus.length };
  });
  console.log(JSON.stringify({ result: 'created', ...created }));
})().catch(error => { console.error('Test provisioning failed: ' + error.message); process.exitCode = 1; }).finally(() => prisma.$disconnect());
