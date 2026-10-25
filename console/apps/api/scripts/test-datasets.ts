import 'reflect-metadata';
import { strict as assert } from 'node:assert';
import { test } from 'node:test';
import { createServer } from 'node:http';
import { AddressInfo } from 'node:net';
import { ConfigService } from '@nestjs/config';
import { Reflector } from '@nestjs/core';
import { PermissionsGuard } from '../src/common/guards/permissions.guard';
import { DatasetsController } from '../src/modules/datasets/datasets.controller';
import { AgentsService, signAgentRequest } from '../src/modules/agents/agents.service';
import { OrgContext } from '../src/common/decorators/current-org.decorator';
import { initialGovernanceFields } from '../../web/src/lib/dataset-governance';

test('Governance draft does not leak structural schema fields into strict API payload', () => {
  const columns = [{ name: 'id', logical_dtype: 'string', nullable: false, role: 'source_identifier',
    precision: null, available_at: null, unit: null }];
  assert.deepEqual(initialGovernanceFields(columns), [{ name: 'id', logical_dtype: 'string',
    role: 'unassigned', unit: null, definition: null, privacy: 'unreviewed',
    available_at: 'unknown', label_definition: null }]);
});

test('Dataset permission does not inherit agent:read', () => {
  const guard = new PermissionsGuard(new Reflector());
  const context = (perms: string[]) => ({ getHandler: () => DatasetsController.prototype.list,
    getClass: () => DatasetsController, switchToHttp: () => ({ getRequest: () => ({ orgContext: { roleKeys: ['MEMBER'], perms } }) }),
  }) as any;
  assert.throws(() => guard.canActivate(context(['agent:read'])), /缺少权限/);
  assert.equal(guard.canActivate(context(['datasets:read'])), true);
});

test('Governance publication requires datasets:manage', () => {
  const guard = new PermissionsGuard(new Reflector());
  const context = (perms: string[]) => ({ getHandler: () => DatasetsController.prototype.saveGovernance,
    getClass: () => DatasetsController, switchToHttp: () => ({ getRequest: () => ({ orgContext: { roleKeys: ['MEMBER'], perms } }) }),
  }) as any;
  assert.throws(() => guard.canActivate(context(['datasets:read'])), /缺少权限/);
  assert.equal(guard.canActivate(context(['datasets:manage'])), true);
});

test('Signed proxy binds dataset query and passes authorized scope', async () => {
  const secret = 'dataset-test-only-secret-longer-than-32-characters';
  const server = createServer((req, res) => {
    const ctx = String(req.headers['x-agent-context']);
    const claims = JSON.parse(Buffer.from(ctx, 'base64url').toString());
    assert.equal(req.url, '/api/workbench/datasets?limit=2');
    assert.deepEqual(claims.scopes, ['datasets:read']);
    assert.equal(claims.visibility, 'self');
    assert.equal(req.headers['x-agent-signature'], signAgentRequest(secret, 'GET', req.url!, '', ctx));
    res.setHeader('Content-Type', 'application/json'); res.end(JSON.stringify({ items: [], next_cursor: null }));
  });
  await new Promise<void>(resolve => server.listen(0, '127.0.0.1', resolve));
  try {
    const service = new AgentsService(new ConfigService({ AGENT_BRIDGE_SECRET: secret,
      AGENT_SERVICE_URL: `http://127.0.0.1:${(server.address() as AddressInfo).port}` }));
    const org: OrgContext = { organizationId: 'org-a', membershipId: 'membership', roleIds: [], roleKeys: ['MEMBER'],
      perms: ['datasets:read'], dataScopes: ['SELF'] };
    assert.deepEqual(await service.request(org, 'actor', 'GET', '/api/workbench/datasets', undefined, undefined, undefined,
      new URLSearchParams({ limit: '2' })), { items: [], next_cursor: null });
    await assert.rejects(service.request(org, 'actor', 'POST', '/api/workbench/datasets'), /未允许/);
    await assert.rejects(service.request(org, 'actor', 'GET', '/api/workbench/datasets', undefined, undefined, undefined,
      new URLSearchParams({ path: '/etc/passwd' })), /未允许/);
  } finally { await new Promise<void>(resolve => server.close(() => resolve())); }
});

test('Retention publication uses datasets:manage and signs the exact policy body', async () => {
  const guard = new PermissionsGuard(new Reflector());
  const context = (perms: string[]) => ({ getHandler: () => DatasetsController.prototype.saveRetention,
    getClass: () => DatasetsController, switchToHttp: () => ({ getRequest: () => ({ orgContext: { roleKeys: ['MEMBER'], perms } }) }),
  }) as any;
  assert.throws(() => guard.canActivate(context(['datasets:read'])), /缺少权限/);
  assert.equal(guard.canActivate(context(['datasets:manage'])), true);
  const secret = 'retention-test-only-secret-longer-than-32-characters';
  const path = '/api/workbench/datasets/12345678-1234-1234-1234-123456789abc/retention';
  const body = { expected_revision: 0, policy: { remove_originals: false, backup_scope: 'external_pending' } };
  const server = createServer((req, res) => {
    let raw = ''; req.on('data', chunk => { raw += chunk.toString(); }); req.on('end', () => {
      const ctx = String(req.headers['x-agent-context']);
      assert.equal(req.url, path); assert.deepEqual(JSON.parse(raw), body);
      assert.deepEqual(JSON.parse(Buffer.from(ctx, 'base64url').toString()).scopes, ['datasets:manage']);
      assert.equal(req.headers['x-agent-signature'], signAgentRequest(secret, 'POST', path, raw, ctx));
      res.setHeader('Content-Type', 'application/json'); res.end(JSON.stringify({ revision: 1 }));
    });
  });
  await new Promise<void>(resolve => server.listen(0, '127.0.0.1', resolve));
  try {
    const service = new AgentsService(new ConfigService({ AGENT_BRIDGE_SECRET: secret,
      AGENT_SERVICE_URL: `http://127.0.0.1:${(server.address() as AddressInfo).port}` }));
    const org: OrgContext = { organizationId: 'org-a', membershipId: 'membership', roleIds: [], roleKeys: ['MEMBER'],
      perms: ['datasets:manage'], dataScopes: ['SELF'] };
    assert.deepEqual(await service.request(org, 'actor', 'POST', path, body), { revision: 1 });
  } finally { await new Promise<void>(resolve => server.close(() => resolve())); }
});

test('One-use file replay is a conflict while other internal authentication errors stay gateway failures', async () => {
  let detail = 'Replayed internal request';
  const server = createServer((_req, res) => {
    res.statusCode = 401;
    res.setHeader('Content-Type', 'application/json');
    res.end(JSON.stringify({ detail }));
  });
  await new Promise<void>(resolve => server.listen(0, '127.0.0.1', resolve));
  try {
    const service = new AgentsService(new ConfigService({ AGENT_BRIDGE_SECRET: 'file-test-only-secret-longer-than-32-characters',
      AGENT_SERVICE_URL: `http://127.0.0.1:${(server.address() as AddressInfo).port}` }));
    const org: OrgContext = { organizationId: 'org-a', membershipId: 'membership', roleIds: [], roleKeys: ['OWNER'],
      perms: ['agent:read'], dataScopes: ['ALL'] };
    const path = '/api/workbench/artifacts/12345678-1234-1234-1234-123456789abc';
    const status = (expected: number) => (error: unknown) => (error as { getStatus(): number }).getStatus() === expected;
    await assert.rejects(service.request(org, 'actor', 'GET', path, undefined, undefined, 'verified-file-context'), status(409));
    await assert.rejects(service.request(org, 'actor', 'GET', path), status(502));
    detail = 'Invalid internal signature';
    await assert.rejects(service.request(org, 'actor', 'GET', path, undefined, undefined, 'verified-file-context'), status(502));
  } finally { await new Promise<void>(resolve => server.close(() => resolve())); }
});
