import 'reflect-metadata';
import { strict as assert } from 'node:assert';
import { randomUUID, createHash } from 'node:crypto';
import { readdir, readFile, rm } from 'node:fs/promises';
import { resolve, join, dirname } from 'node:path';
import { pathToFileURL } from 'node:url';
import { createServer } from 'node:http';
import { createServer as createNetServer, AddressInfo } from 'node:net';
import { PrismaClient } from '@prisma/client';
import { PrismaService } from '../src/prisma/prisma.service';
import { ChatService } from '../src/modules/chat/chat.service';
import { ApiKeysService } from '../src/modules/apikeys/apikeys.service';
import { ApiKeysController } from '../src/modules/apikeys/apikeys.controller';
import { AuditService } from '../src/modules/audit/audit.service';
import { RealtimeEventsService } from '../src/modules/realtime/realtime-events.service';
import { UsageService } from '../src/modules/usage/usage.service';
import { enableRls } from './enable-rls';

async function waitFor(predicate: () => boolean) {
  const deadline = Date.now() + 10_000;
  while (!predicate()) {
    if (Date.now() > deadline) throw new Error('Timed out waiting for mock upstream');
    await new Promise((r) => setTimeout(r, 20));
  }
}

async function main() {
  // Always create a separate cluster. Never connect to .env or modify the developer database.
  const importEsm = new Function('specifier', 'return import(specifier)') as (specifier: string) => Promise<any>;
  const { default: EmbeddedPostgres } = await importEsm(pathToFileURL(require.resolve('embedded-postgres')).href);
  const probe = createNetServer();
  await new Promise<void>((r) => probe.listen(0, '127.0.0.1', r));
  const pgPort = (probe.address() as AddressInfo).port;
  await new Promise<void>((r) => probe.close(() => r()));
  const testRoot = resolve(process.cwd(), '.pgdata-tests');
  const databaseDir = join(testRoot, randomUUID());
  const password = randomUUID();
  const pg = new EmbeddedPostgres({ databaseDir, user: 'llm_test_admin', password, port: pgPort,
    persistent: true, postgresFlags: ['-h', '127.0.0.1', '-c', 'listen_addresses=127.0.0.1'],
    onLog: () => {}, onError: () => {} });
  const held = new Map<string, () => void>();
  const bodies: Array<{ max_tokens: number; messages: Array<{ role: string; content: string }> }> = [];
  const upstream = createServer(async (req, res) => {
    const chunks: Buffer[] = [];
    for await (const chunk of req) chunks.push(Buffer.from(chunk));
    const body = JSON.parse(Buffer.concat(chunks).toString());
    bodies.push(body);
    const content = body.messages[body.messages.length - 1].content;
    const reply = () => {
      if (res.writableEnded || res.destroyed) return;
      if (content === 'rejected') { res.writeHead(401); res.end('private upstream error'); return; }
      if (content === 'malformed') { res.writeHead(200); res.end('{invalid'); return; }
      res.setHeader('Content-Type', 'application/json');
      res.end(JSON.stringify({ choices: [{ message: { content: `reply-${content}` } }],
        ...(content === 'missing-usage' ? {} : { usage: { prompt_tokens: 10, completion_tokens: 5 } }) }));
    };
    if (content.startsWith('hold-')) held.set(content, reply); else reply();
  });
  let admin: PrismaClient | undefined;
  let app: PrismaService | undefined;
  let sql: any;
  let checks = 0;
  const check = async (name: string, fn: () => Promise<void>) => {
    await fn(); checks++; console.log(`PASS ${name}`);
  };
  try {
    await pg.initialise();
    await pg.start();
    await pg.createDatabase('llm_regression');
    sql = pg.getPgClient('llm_regression', '127.0.0.1');
    await sql.connect();
    const migrations = resolve(__dirname, '../prisma/migrations');
    for (const migration of (await readdir(migrations)).filter((name) => /^\d/.test(name)).sort()) {
      await sql.query(await readFile(join(migrations, migration, 'migration.sql'), 'utf8'));
      if (migration.endsWith('_init')) {
        await sql.query(`INSERT INTO sys_user (id, email, name, updated_at) VALUES ('legacy-user', 'legacy@example.invalid', 'Legacy', CURRENT_TIMESTAMP);
          INSERT INTO org_organization (id, name, slug, updated_at) VALUES ('legacy-org', 'Legacy', 'legacy', CURRENT_TIMESTAMP);
          INSERT INTO sys_role (id, name, role_key) VALUES ('legacy-admin', 'Admin', 'ADMIN');
          INSERT INTO ai_usage_record (id, organization_id, user_id, provider_slug, model_slug, tokens_in, tokens_out, success)
            VALUES ('legacy-usage', 'legacy-org', 'legacy-user', 'mock', 'mock', 0, 0, false);`);
      }
    }
    await sql.query(`CREATE ROLE llm_app LOGIN PASSWORD '${password}' NOSUPERUSER NOBYPASSRLS;
      GRANT USAGE ON SCHEMA public TO llm_app;
      GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO llm_app;
      GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO llm_app;`);
    admin = new PrismaClient({ datasources: { db: { url: `postgresql://llm_test_admin:${password}@127.0.0.1:${pgPort}/llm_regression` } } });
    app = new PrismaService({ datasources: { db: { url: `postgresql://llm_app:${password}@127.0.0.1:${pgPort}/llm_regression` } } });
    await enableRls(admin);
    await enableRls(admin); // policy reruns must preserve the SELECT-only lookup.
    await new Promise<void>((r) => upstream.listen(0, '127.0.0.1', r));
    process.env.LLM_REGRESSION_UPSTREAM_KEY = 'test-only';
    const user = await admin.user.create({ data: { email: 'test@example.invalid', name: 'Test' } });
    const orgA = await admin.organization.create({ data: { name: 'A', slug: 'a', monthlyTokenQuota: 180n } });
    const orgB = await admin.organization.create({ data: { name: 'B', slug: 'b' } });
    const provider = await admin.aiProvider.create({ data: { slug: 'mock', name: 'Mock',
      baseUrl: `http://127.0.0.1:${(upstream.address() as AddressInfo).port}`,
      envKey: 'LLM_REGRESSION_UPSTREAM_KEY' } });
    const model = await admin.aiModel.create({ data: { providerId: provider.id, slug: 'mock-model', name: 'Mock',
      contextWindow: 2048, maxOutputTokens: 120, pricePerMTokIn: 1, pricePerMTokOut: 2 } });
    const chat = new ChatService(app, new RealtimeEventsService(), new AuditService());
    const keys = new ApiKeysService(app);
    const usage = new UsageService(app);
    const session = (orgId: string) => chat.createSession(orgId, user.id, model.id);
    const orgContext = (organizationId: string) => ({ organizationId }) as any;
    const req = { traceId: randomUUID(), ip: '127.0.0.1' } as any;

    await check('migration backfills failed records and existing ADMIN permission without reseeding', async () => {
      const old = await admin!.usageRecord.findUniqueOrThrow({ where: { id: 'legacy-usage' } });
      assert.equal(old.status, 'FAILED'); assert.ok(old.completedAt);
      assert.equal(await admin!.roleMenu.count({ where: { roleId: 'legacy-admin', menuId: 'btn_org_edit' } }), 1);
    });

    await check('real NOBYPASSRLS role cannot read/write another tenant or child messages', async () => {
      const role = await app!.$queryRaw<Array<{ rolsuper: boolean; rolbypassrls: boolean }>>`
        SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user`;
      assert.equal(role[0].rolsuper, false); assert.equal(role[0].rolbypassrls, false);
      const a = await session(orgA.id);
      await admin!.chatMessage.create({ data: { sessionId: a.id, role: 'USER', content: 'private' } });
      assert.equal((await app!.chatSession.findMany()).length, 0);
      assert.equal((await app!.withOrg(orgB.id, (tx) => tx.chatMessage.findMany({ where: { sessionId: a.id } }))).length, 0);
      await assert.rejects(() => app!.withOrg(orgB.id, (tx) => tx.chatMessage.create({
        data: { sessionId: a.id, role: 'USER', content: 'forbidden' },
      })));
    });

    await check('hash-scoped API key lookup works, rejects expired/revoked keys, exposes no hash', async () => {
      const a = await keys.create(orgA.id, user.id, 'A');
      const b = await keys.create(orgB.id, user.id, 'B');
      assert.equal((await keys.verify(a.plaintextKey))?.organizationId, orgA.id);
      assert.equal('keyHash' in (await keys.verify(a.plaintextKey))!, false);
      assert.equal(await keys.verify('invalid'), null);
      const hash = createHash('sha256').update(a.plaintextKey).digest('hex');
      const rows = await app!.withApiKeyLookup(hash, (tx) => tx.apiKey.findMany());
      assert.deepEqual(rows.map((r) => r.id), [a.id]);
      const updated = await app!.withApiKeyLookup(hash, (tx) => tx.apiKey.updateMany({ where: { id: a.id }, data: { name: 'forbidden' } }));
      assert.equal(updated.count, 0);
      await keys.revoke(orgA.id, a.id);
      assert.equal(await keys.verify(a.plaintextKey), null);
      await admin!.apiKey.update({ where: { id: b.id }, data: { expiresAt: new Date(0) } });
      assert.equal(await keys.verify(b.plaintextKey), null);
      assert.equal((await app!.apiKey.findMany()).length, 0); // GUC did not leak from pool.
    });

    await check('API key business write rolls back when its audit transaction fails', async () => {
      const before = await admin!.apiKey.count();
      const controller = new ApiKeysController(app!, keys, { record: async () => { throw new Error('audit failure'); } } as any);
      await assert.rejects(() => controller.create({ name: 'rollback' }, orgContext(orgA.id), { id: user.id }, req));
      assert.equal(await admin!.apiKey.count(), before);
      const real = new ApiKeysController(app!, keys, new AuditService());
      const created = await real.create({ name: 'audited' }, orgContext(orgA.id), { id: user.id }, req);
      assert.equal(await admin!.operLog.count({ where: { resourceId: created.id } }), 1);
    });

    await check('parallel requests cannot spend the same remaining quota', async () => {
      const a = await session(orgA.id); const b = await session(orgA.id);
      const tasks = [chat.sendMessage(orgA.id, user.id, a.id, 'hold-quota-a'), chat.sendMessage(orgA.id, user.id, b.id, 'hold-quota-b')];
      tasks.forEach((t) => void t.catch(() => {}));
      await waitFor(() => held.has('hold-quota-a') || held.has('hold-quota-b'));
      const otherIndex = held.has('hold-quota-a') ? 1 : 0;
      await assert.rejects(() => tasks[otherIndex]);
      const pending = await admin!.usageRecord.findMany({ where: { organizationId: orgA.id, status: 'PENDING' } });
      assert.equal(pending.length, 1); assert.ok(pending[0].reservedTokens <= 180n);
      held.get(held.has('hold-quota-a') ? 'hold-quota-a' : 'hold-quota-b')!();
      const results = await Promise.allSettled(tasks);
      assert.equal(results.filter((r) => r.status === 'fulfilled').length, 1);
      assert.equal(await admin!.usageRecord.count({ where: { organizationId: orgA.id, status: 'PENDING' } }), 0);
    });

    await check('same session rejects a second turn; deletion still settles the paid call', async () => {
      const s = await session(orgB.id);
      const task = chat.sendMessage(orgB.id, user.id, s.id, 'hold-delete');
      void task.catch(() => {});
      await waitFor(() => held.has('hold-delete'));
      await assert.rejects(() => chat.sendMessage(orgB.id, user.id, s.id, 'duplicate'), (e: any) => e.getResponse().code === 'SESSION_BUSY');
      const record = await admin!.usageRecord.findFirstOrThrow({ where: { sessionId: s.id } });
      await chat.deleteSession(orgB.id, user.id, s.id);
      held.get('hold-delete')!();
      assert.equal('sessionDeleted' in (await task), true);
      const settled = await admin!.usageRecord.findUniqueOrThrow({ where: { id: record.id } });
      assert.equal(settled.sessionId, null); assert.equal(settled.status, 'SUCCEEDED');
      assert.equal(settled.tokensIn + settled.tokensOut, 15); assert.equal(settled.reservedTokens, 0n);
      assert.equal(settled.cost!.toNumber(), 0.00002);
    });

    await check('organization inflight cap holds across different sessions', async () => {
      const sessions = await Promise.all(Array.from({ length: 5 }, () => session(orgB.id)));
      const tasks = sessions.slice(0, 4).map((s, i) => chat.sendMessage(orgB.id, user.id, s.id, `hold-cap-${i}`));
      tasks.forEach((t) => void t.catch(() => {}));
      await waitFor(() => Array.from({ length: 4 }, (_, i) => held.has(`hold-cap-${i}`)).every(Boolean));
      await assert.rejects(() => chat.sendMessage(orgB.id, user.id, sessions[4].id, 'fifth'), (e: any) => e.getResponse().code === 'TOO_MANY_CALLS');
      Array.from({ length: 4 }, (_, i) => held.get(`hold-cap-${i}`)!());
      await Promise.all(tasks);
    });

    await check('latest context is sent in order and oversized input is rejected before fetch', async () => {
      const s = await session(orgB.id);
      for (let i = 0; i < 15; i++) {
        await admin!.chatMessage.create({ data: { sessionId: s.id, role: 'USER', content: `q${i}`, createdAt: new Date(i * 2000) } });
        await admin!.chatMessage.create({ data: { sessionId: s.id, role: 'ASSISTANT', content: `a${i}`, createdAt: new Date(i * 2000 + 1000) } });
      }
      await chat.sendMessage(orgB.id, user.id, s.id, 'recent');
      const sent = bodies[bodies.length - 1].messages;
      assert.equal(sent[0].content, 'q5'); assert.equal(sent[sent.length - 2].content, 'a14');
      const before = bodies.length;
      await assert.rejects(() => chat.sendMessage(orgB.id, user.id, s.id, 'x'.repeat(3000)));
      assert.equal(bodies.length, before);
      await chat.sendMessage(orgB.id, user.id, s.id, 'x'.repeat(1990));
      assert.equal(bodies[bodies.length - 1].max_tokens, 10);
    });

    await check('crashed calls free concurrency slots but retain budget, even across month boundaries', async () => {
      const c = await admin!.organization.create({ data: { name: 'C', slug: 'c' } });
      const s = await session(c.id);
      const stale = await admin!.usageRecord.create({ data: { organizationId: c.id, userId: user.id,
        sessionId: s.id, providerSlug: 'mock', modelSlug: 'mock-model', tokensIn: 0, tokensOut: 0,
        success: false, status: 'PENDING', reservedTokens: 999n, createdAt: new Date(Date.now() - 40 * 86_400_000) } });
      await chat.sendMessage(c.id, user.id, s.id, 'after-crash');
      const heldRecord = await admin!.usageRecord.findUniqueOrThrow({ where: { id: stale.id } });
      assert.equal(heldRecord.status, 'UNKNOWN'); assert.equal(heldRecord.reservedTokens, 999n);
      await admin!.organization.update({ where: { id: c.id }, data: { monthlyTokenQuota: 999n } });
      await assert.rejects(() => chat.sendMessage(c.id, user.id, s.id, 'cannot-refund-unknown'),
        (e: any) => e.getResponse().code === 'QUOTA_EXCEEDED');
    });

    await check('missing usage is charged as estimated, rejection releases, malformed response retains reservation', async () => {
      const s = await session(orgB.id);
      await chat.sendMessage(orgB.id, user.id, s.id, 'missing-usage');
      const estimated = await admin!.usageRecord.findFirstOrThrow({ where: { sessionId: s.id } });
      assert.equal(estimated.usageEstimated, true); assert.ok(estimated.tokensIn > 0); assert.equal(estimated.tokensOut, 120);
      await assert.rejects(() => chat.sendMessage(orgB.id, user.id, s.id, 'rejected'));
      const rejected = await admin!.usageRecord.findFirstOrThrow({ where: { sessionId: s.id, status: 'FAILED' } });
      assert.equal(rejected.reservedTokens, 0n);
      await assert.rejects(() => chat.sendMessage(orgB.id, user.id, s.id, 'malformed'));
      const unknown = await admin!.usageRecord.findFirstOrThrow({ where: { sessionId: s.id, status: 'UNKNOWN' } });
      assert.ok(unknown.reservedTokens > 0n);
      const summary = await usage.summary(orgB.id);
      assert.equal(summary.unknownCalls, 1); assert.equal(summary.estimatedCalls, 1);
      assert.equal(summary.reservedTokens, unknown.reservedTokens.toString());
      const records = await usage.records(orgB.id, 1, 100);
      assert.ok(records.items.every((r) => r.cost === null || typeof r.cost === 'number'));
      assert.equal((await usage.records(orgB.id, 1, 100, undefined, '2000-01')).total, 0);
    });

    console.log(`Integration checks: ${checks} passed (isolated PostgreSQL + mock HTTP upstream).`);
  } finally {
    for (const reply of held.values()) reply();
    await app?.$disconnect();
    await admin?.$disconnect();
    await sql?.end();
    upstream.closeAllConnections();
    await new Promise<void>((r) => upstream.close(() => r()));
    await pg.stop();
    // Checked absolute path: delete only the unique cluster created by this test.
    assert.equal(dirname(resolve(databaseDir)), testRoot);
    await rm(databaseDir, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 });
    delete process.env.LLM_REGRESSION_UPSTREAM_KEY;
  }
}

main().catch((error) => { console.error(error); process.exitCode = 1; });
