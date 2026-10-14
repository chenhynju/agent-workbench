import 'reflect-metadata';
import { test } from 'node:test';
import { strict as assert } from 'node:assert';
import { AuthService } from '../src/modules/auth/auth.service';
import { escapeMailText } from '../src/modules/mail/mail.service';
import { plainToInstance } from 'class-transformer';
import { validate } from 'class-validator';
import { RegisterDto } from '../src/modules/auth/dto/register.dto';
import { OrganizationsController } from '../src/modules/organizations/organizations.controller';

function fixture(overrides: { existing?: boolean; sent?: boolean; live?: boolean; count?: number } = {}) {
  const observed: any = { issued: 0, tokens: [], memberships: [] };
  const user = { id: 'user', email: 'new@example.test', name: '测试', status: 'NORMAL', tokenVersion: 0 };
  const tx: any = {
    $executeRaw: async () => 1,
    user: { create: async ({ data }: any) => { observed.user = data; return { ...user, ...data }; }, update: async () => user },
    organization: { create: async ({ data }: any) => { observed.org = data; return { id: 'org', ...data }; } },
    membership: { create: async ({ data }: any) => { observed.memberships.push(data); return { id: 'membership' }; } },
    membershipRole: { create: async () => ({}) },
    emailVerificationToken: { findFirst: async () => null, create: async ({ data }: any) => { observed.tokens.push(data); return data; } },
  };
  const prisma: any = {
    $queryRaw: async () => [{ count: overrides.count ?? 1 }],
    user: { findUnique: async () => overrides.existing ? user : null },
    provision: async (run: any) => run(tx), withUser: async (_id: string, run: any) => run(tx),
  };
  const service = new AuthService(prisma,
    { sign: () => { observed.issued++; return 'synthetic-token'; } } as never,
    { get: (key: string) => key === 'WEB_URL' ? 'https://agent.example.test' : 'false' } as never,
    { isEnabled: () => false } as never,
    { cloneTemplateRoles: async () => new Map([['OWNER', 'role']]) } as never,
    { record: async () => {} } as never,
    { isLive: overrides.live ?? true, sendVerificationEmail: async (_to: string, url: string) => {
      observed.url = url; if (overrides.sent === false) throw new Error('synthetic provider failure'); return { provider: 'resend' };
    } } as never);
  return { service, observed, prisma, tx, user };
}
async function production(run: () => Promise<void>) {
  const before = process.env.NODE_ENV; process.env.NODE_ENV = 'production';
  try { await run(); } finally { if (before === undefined) delete process.env.NODE_ENV; else process.env.NODE_ENV = before; }
}
const input = () => ({ email: 'NEW@EXAMPLE.TEST', name: '测试', password: 'Synthetic-pass-2026', organizationName: '测试工作区' });

test('DTO normalizes email and rejects whitespace names, oversized workspace and invalid email', async () => {
  const dto = plainToInstance(RegisterDto, { ...input(), email: ' NEW@EXAMPLE.TEST ', name: ' 测试 ' });
  assert.equal(dto.email, 'new@example.test'); assert.equal(dto.name, '测试'); assert.equal((await validate(dto)).length, 0);
  for (const extra of [{ name: '   ' }, { organizationName: 'x'.repeat(65) }, { email: 'invalid' }])
    assert.ok((await validate(plainToInstance(RegisterDto, { ...input(), ...extra }))).length > 0);
});
test('Production registration hashes password, creates isolated limited workspace, sends verification and issues no session', () => production(async () => {
  const { service, observed } = fixture(); const result = await service.register(input(), { ip: 'synthetic', traceId: 'test' });
  assert.equal(result.requireEmailVerification, true); assert.equal(result.emailSent, true); assert.equal(observed.issued, 0);
  assert.equal(observed.user.email, 'new@example.test'); assert.notEqual(observed.user.passwordHash, input().password);
  assert.equal(observed.org.monthlyTokenQuota, 100000n); assert.match(observed.org.slug, /^org-[a-z0-9_-]+$/);
  assert.equal(observed.memberships[0].organizationId, 'org'); assert.equal(observed.tokens.length, 1);
  assert.equal(observed.tokens[0].tokenHash.length, 64); assert.ok(!observed.url.includes(observed.tokens[0].tokenHash));
}));
test('Production rejects short and bcrypt-truncated Unicode passwords before provisioning', () => production(async () => {
  const { service, observed } = fixture();
  await assert.rejects(service.register({ ...input(), password: '12345678' }, { ip: '', traceId: '' }));
  await assert.rejects(service.register({ ...input(), password: '密'.repeat(25) }, { ip: '', traceId: '' }));
  assert.equal(observed.user, undefined);
}));
test('Unavailable mail disables production signup without creating an account', () => production(async () => {
  const { service, observed } = fixture({ live: false });
  assert.equal(service.getEnabledOAuthProviders().email_signup, false);
  await assert.rejects(service.register(input(), { ip: '', traceId: '' })); assert.equal(observed.user, undefined);
}));
test('Duplicate identity and distributed registration rate limit prevent new users', () => production(async () => {
  for (const options of [{ existing: true }, { count: 21 }]) {
    const { service, observed } = fixture(options); await assert.rejects(service.register(input(), { ip: '', traceId: '' }));
    assert.equal(observed.user, undefined);
  }
}));
test('Provider failure keeps unverified account and truthfully returns emailSent=false', () => production(async () => {
  const { service, observed } = fixture({ sent: false }); const result = await service.register(input(), { ip: '', traceId: '' });
  assert.equal(result.emailSent, false); assert.equal(result.requireEmailVerification, true); assert.equal(observed.issued, 0);
}));
test('Verification token has exactly one winner under concurrent submissions', async () => {
  const { service, prisma, tx, user, observed } = fixture(); let consumed = false;
  const record = { id: 'verification', userId: user.id, expiresAt: new Date(Date.now() + 60_000), consumedAt: null, user };
  prisma.withEmailVerifyLookup = async (run: any) => run({ emailVerificationToken: { findUnique: async () => record } });
  tx.emailVerificationToken.updateMany = async () => { const count = consumed ? 0 : 1; consumed = true; return { count }; };
  const results = await Promise.allSettled([service.verifyEmail('synthetic-one-use'), service.verifyEmail('synthetic-one-use')]);
  assert.equal(results.filter(x => x.status === 'fulfilled').length, 1); assert.equal(observed.issued, 1);
});
test('Email display names and URLs cannot inject HTML', () => {
  assert.equal(escapeMailText('<img src="x">&\''), '&lt;img src=&quot;x&quot;&gt;&amp;&#39;');
});
test('Workspace cap counts own memberships without a role join and blocks before provisioning', async () => {
  let created = false;
  const tx: any = { $executeRaw: async () => 1, user: { findUnique: async () => ({ isPlatformAdmin: false }) },
    membership: { count: async ({ where }: any) => { assert.deepEqual(where, { userId: 'user', status: 'ACTIVE' }); return 3; } },
    organization: { create: async () => { created = true; } } };
  const controller = new OrganizationsController({ provision: async (run: any) => run(tx) } as never, {} as never, {} as never);
  await assert.rejects(controller.create({ name: 'extra' }, { id: 'user' }, { traceId: '', ip: '' } as never)); assert.equal(created, false);
});
