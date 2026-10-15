import 'reflect-metadata';
import { strict as assert } from 'node:assert';
import { test } from 'node:test';
import { createServer } from 'node:http';
import { AddressInfo } from 'node:net';
import { Reflector } from '@nestjs/core';
import { PermissionsGuard } from '../src/common/guards/permissions.guard';
import { OrganizationsController } from '../src/modules/organizations/organizations.controller';
import { completedHistory, inputBudget, requestCompletion, HistoryMessage } from '../src/modules/chat/completion';
import { createRequestGate } from '../../web/src/lib/latest-request';
import { AiCatalogController } from '../src/modules/ai-catalog/ai-catalog.controller';
import { ChatService } from '../src/modules/chat/chat.service';

test('Playground exposes only configured models and does not return credential variable names', async () => {
  const envKey = 'PLAYGROUND_REGRESSION_KEY';
  process.env[envKey] = 'test-only';
  try {
    const catalog = new AiCatalogController({ aiModel: { findMany: async () => [
      { id: 'ready', provider: { slug: 'ready', name: 'Ready', envKey } },
      { id: 'missing', provider: { slug: 'missing', name: 'Missing', envKey: 'PLAYGROUND_MISSING_KEY' } },
    ] } } as never);
    const models = await catalog.models();
    assert.deepEqual(models, [{ id: 'ready', provider: { slug: 'ready', name: 'Ready' } }]);
  } finally { delete process.env[envKey]; }
});

test('Playground rejects an unconfigured model before creating a session', async () => {
  const service = new ChatService({ withOrgUser: async (_org: string, _user: string, run: (tx: unknown) => unknown) => run({
    aiModel: { findFirst: async () => ({ provider: { envKey: 'PLAYGROUND_MISSING_KEY' } }) },
    chatSession: { create: async () => { assert.fail('Unavailable model must not create a session'); } },
  }) } as never, {} as never, {} as never);
  await assert.rejects(service.createSession('org', 'user', 'model'), error =>
    (error as {getResponse: () => {code: string}}).getResponse().code === 'MODEL_UNAVAILABLE');
});

test('latest completed turns replace old history and exclude failed/orphaned user turns', () => {
  const messages: Array<HistoryMessage & { error: string | null }> = Array.from({ length: 25 }, (_, i) => [
    { role: 'USER' as const, content: `question-${i}`, error: null },
    { role: 'ASSISTANT' as const, content: `answer-${i}`, error: null },
  ]).flat();
  messages.push({ role: 'USER', content: 'failed-question', error: null },
    { role: 'ASSISTANT', content: 'failure', error: '502' },
    { role: 'USER', content: 'orphan', error: null });
  const history = completedHistory(messages);
  assert.equal(history.length, 20);
  assert.equal(history[0].content, 'question-15');
  assert.equal(history[history.length - 1]?.content, 'answer-24');
  assert.ok(inputBudget([{ role: 'USER', content: '你好' }]) > inputBudget([{ role: 'USER', content: 'hi' }]));
});

test('A → B → A navigation and later requests invalidate stale responses', () => {
  const gate = createRequestGate();
  const a = gate.begin();
  gate.invalidate();
  const b = gate.begin();
  gate.invalidate();
  const aAgain = gate.begin();
  assert.equal(gate.isCurrent(a), false);
  assert.equal(gate.isCurrent(b), false);
  assert.equal(gate.isCurrent(aAgain), true);
  gate.invalidate();
  assert.equal(gate.isCurrent(aAgain), false);
});

test('organization update rejects MEMBER and accepts only org:edit or OWNER', () => {
  const guard = new PermissionsGuard(new Reflector());
  const context = (roleKeys: string[], perms: string[]) => ({
    getHandler: () => OrganizationsController.prototype.update,
    getClass: () => OrganizationsController,
    switchToHttp: () => ({ getRequest: () => ({ orgContext: { roleKeys, perms } }) }),
  }) as any;
  assert.throws(() => guard.canActivate(context(['MEMBER'], [])), /缺少权限/);
  assert.equal(guard.canActivate(context(['ADMIN'], ['org:edit'])), true);
  assert.equal(guard.canActivate(context(['OWNER'], [])), true);
});

test('upstream deadline covers a stalled body after headers arrive', async () => {
  const server = createServer((_req, res) => {
    res.writeHead(200, { 'Content-Type': 'application/json' });
    res.flushHeaders();
    res.write('{"choices":');
  });
  await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve));
  try {
    const { port } = server.address() as AddressInfo;
    const result = await requestCompletion(`http://127.0.0.1:${port}`, 'test-only',
      { model: 'test', max_tokens: 1, messages: [] }, 150);
    assert.equal(result.uncertain, true);
    assert.match(result.error!, /超时/);
  } finally {
    server.closeAllConnections();
    await new Promise<void>((resolve) => server.close(() => resolve()));
  }
});

test('upstream rejection is definitive and never returns its secret-bearing body', async () => {
  const server = createServer((_req, res) => {
    res.writeHead(403); res.end('sensitive-key-value');
  });
  await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve));
  try {
    const { port } = server.address() as AddressInfo;
    const result = await requestCompletion(`http://127.0.0.1:${port}`, 'test-only',
      { model: 'test', max_tokens: 1, messages: [] });
    assert.equal(result.uncertain, false);
    assert.equal(result.error, '模型供应商返回 HTTP 403');
  } finally {
    server.closeAllConnections();
    await new Promise<void>((resolve) => server.close(() => resolve()));
  }
});

test('a known upstream rejection stays definitive when body disposal fails', async (t) => {
  t.mock.method(globalThis, 'fetch', async () => new Response(new ReadableStream({
    cancel() { throw new Error('sensitive-disposal-detail'); },
  }), { status: 403 }));
  const result = await requestCompletion('http://unused.test', 'test-only',
    { model: 'test', max_tokens: 1, messages: [] });
  assert.equal(result.uncertain, false);
  assert.equal(result.error, '模型供应商返回 HTTP 403');
});
