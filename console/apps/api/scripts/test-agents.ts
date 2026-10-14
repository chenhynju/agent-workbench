import 'reflect-metadata';
import { strict as assert } from 'node:assert';
import { test } from 'node:test';
import { createHash, createHmac } from 'node:crypto';
import { Reflector } from '@nestjs/core';
import { PermissionsGuard } from '../src/common/guards/permissions.guard';
import { AgentsController } from '../src/modules/agents/agents.controller';
import { signAgentRequest } from '../src/modules/agents/agents.service';

test('Agent permissions distinguish research from approval', () => {
  const guard = new PermissionsGuard(new Reflector());
  const context = (method: keyof AgentsController, perms: string[]) => ({
    getHandler: () => AgentsController.prototype[method], getClass: () => AgentsController,
    switchToHttp: () => ({ getRequest: () => ({ orgContext: { roleKeys: ['MEMBER'], perms } }) }),
  }) as any;
  assert.equal(guard.canActivate(context('create', ['agent:create'])), true);
  assert.throws(() => guard.canActivate(context('operations', ['agent:manage'])), /缺少权限/);
  assert.equal(guard.canActivate(context('operations', ['agent:observe'])), true);
  assert.throws(() => guard.canActivate(context('decide', ['agent:create'])), /缺少权限/);
  assert.equal(guard.canActivate(context('decide', ['agent:approve'])), true);
  assert.throws(() => guard.canActivate(context('create', ['agent:approve'])), /缺少权限/);
});

test('Internal signature binds method, path, body and identity context', () => {
  const secret = 'shared-test-secret';
  const digest = createHash('sha256').update('{"approved":true}').digest('hex');
  const expected = createHmac('sha256', secret).update(['POST', '/api/runs/123/decision', digest, 'context'].join('\n')).digest('hex');
  assert.equal(signAgentRequest(secret, 'POST', '/api/runs/123/decision', '{"approved":true}', 'context'), expected);
  assert.notEqual(signAgentRequest(secret, 'POST', '/api/runs/123/decision', '{"approved":false}', 'context'), expected);
  assert.notEqual(signAgentRequest(secret, 'GET', '/api/runs/123/decision', '{"approved":true}', 'context'), expected);
});
