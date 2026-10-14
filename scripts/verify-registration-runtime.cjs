// Real PostgreSQL lifecycle on a synthetic disabled QA account; no external email.
const { randomUUID } = require('node:crypto');
const assert = require('node:assert/strict');
const { ConfigService } = require('/workspace/apps/api/node_modules/@nestjs/config');
const { JwtService } = require('/workspace/apps/api/node_modules/@nestjs/jwt');
process.env.NODE_ENV = 'production';
process.env.DATABASE_URL = `postgresql://llm_app:${encodeURIComponent(process.env.CONSOLE_DB_PASSWORD)}@postgres:5432/workbench`;
const { PrismaService } = require('/workspace/apps/api/dist/prisma/prisma.service');
const { AuthService } = require('/workspace/apps/api/dist/modules/auth/auth.service');
const { ProvisioningService } = require('/workspace/apps/api/dist/modules/provisioning/provisioning.service');
const { AuditService } = require('/workspace/apps/api/dist/modules/audit/audit.service');
const prisma = new PrismaService();
let qaUser;
(async () => {
  await prisma.$connect();
  let verificationUrl;
  const mail = { isLive: true, sendVerificationEmail: async (_email, url) => { verificationUrl = url; return { provider: 'resend' }; } };
  const config = new ConfigService({ WEB_URL: 'https://agent.purelamp.uk', REQUIRE_EMAIL_VERIFICATION: 'true' });
  const auth = new AuthService(prisma, new JwtService(), config, {}, new ProvisioningService(), new AuditService(), mail);
  const email = 'registration-qa-' + randomUUID() + '@example.invalid';
  const password = 'Qa-' + randomUUID();
  const meta = { ip: 'registration-internal-qa', traceId: randomUUID() };
  const result = await auth.register({ email, password, name: '注册链路合成验收', organizationName: '注册合成验收工作区' }, meta);
  assert.equal(result.requireEmailVerification, true); assert.equal(result.emailSent, true); assert.equal(result.accessToken, undefined);
  qaUser = await prisma.user.findUnique({ where: { email }, select: { id: true, emailVerifiedAt: true, isPlatformAdmin: true } });
  assert.equal(qaUser.emailVerifiedAt, null); assert.equal(qaUser.isPlatformAdmin, false);
  await assert.rejects(auth.login({ email, password }, meta), e => e.getResponse().code === 'EMAIL_NOT_VERIFIED');
  const token = new URL(verificationUrl).searchParams.get('token');
  const outcomes = await Promise.allSettled([auth.verifyEmail(token), auth.verifyEmail(token)]);
  assert.equal(outcomes.filter(x => x.status === 'fulfilled').length, 1);
  const signed = await auth.login({ email: email.toUpperCase(), password }, meta); assert.ok(signed.accessToken);
  const org = await prisma.withUser(qaUser.id, tx => tx.membership.findFirst({ where: { userId: qaUser.id }, include: { organization: true } }));
  assert.equal(org.organization.monthlyTokenQuota, 100000n);
  const foreign = await prisma.withOrg(org.organizationId, tx => tx.role.count({ where: { organizationId: { not: org.organizationId } } }));
  assert.equal(foreign, 0);
  const audits = await prisma.withOrg(org.organizationId, tx => tx.operLog.count({ where: { action: 'auth:register' } })); assert.equal(audits, 1);
  console.log(JSON.stringify({ registration_pg_lifecycle: 'passed', unverified_login: 'blocked', verification_race_winners: 1, private_workspace: true, quota: '100000', audit_records: 1, email_delivery: 'mocked_not_real' }));
})().catch(error => { console.error('Registration PG smoke failed: ' + error.name); process.exitCode = 1; })
  .finally(async () => {
    if (qaUser) await prisma.withUser(qaUser.id, tx => tx.user.update({ where: { id: qaUser.id }, data: { status: 'DISABLED', tokenVersion: { increment: 1 } } }));
    await prisma.$disconnect();
  });
