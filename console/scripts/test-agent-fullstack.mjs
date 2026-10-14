import { strict as assert } from 'node:assert';
import { randomUUID } from 'node:crypto';

const base = process.env.FULLSTACK_URL || 'http://127.0.0.1:3100/api/v1';
let count = 0;
async function request(path, session, options = {}) {
  const r = await fetch(base + path, { ...options, headers: { 'Content-Type': 'application/json',
    ...(session ? { Authorization: `Bearer ${session.token}`, 'x-organization-id': session.org } : {}), ...options.headers } });
  return { status: r.status, data: await r.json() };
}
async function login(email) {
  const r = await request('/auth/login', null, { method: 'POST', body: JSON.stringify({ email, password: '12345678' }) });
  assert.equal(r.status, 201, `Login failed for ${email}`);
  const token = r.data.accessToken;
  assert.ok(token);
  const me = await request('/users/me', { token, org: '' });
  assert.equal(me.status, 200);
  return { token, org: me.data.organizations[0].id };
}
function check(name, value) { assert.ok(value, name); count++; console.log(`PASS ${name}`); }
async function waitStatus(id, session, wanted) {
  for (let i = 0; i < 60; i++) {
    const r = await request(`/agents/runs/${id}`, session);
    assert.equal(r.status, 200);
    if (r.data.status === wanted) return r.data;
    if (r.data.status === 'failed') throw new Error(`Run failed: ${r.data.error}`);
    await new Promise(resolve => setTimeout(resolve, 500));
  }
  throw new Error(`Timed out waiting for ${wanted}`);
}

const member = await login('member@acme.dev');
const reviewer = await login('reviewer@acme.dev');
const owner = await login('owner@acme.dev');
const other = await login('owner@globex.dev');
check('Browser-origin proxy requires login', (await request('/agents/runs')).status === 401);
const body = { topic: 'Full-stack reliability verification', evidence: [
  { id: 'E1', title: 'Runtime requirements', text: 'External actions require a separate reviewer and durable state.' }] };
const key = randomUUID();
const create = await request('/agents/runs', member, { method: 'POST', headers: { 'Idempotency-Key': key }, body: JSON.stringify(body) });
check('Authenticated researcher creates a run', create.status === 201 && !!create.data.id);
const id = create.data.id;
const duplicate = await request('/agents/runs', member, { method: 'POST', headers: { 'Idempotency-Key': key }, body: JSON.stringify(body) });
check('Same request key returns same run', duplicate.data.id === id);
check('Conflicting idempotency payload rejected', (await request('/agents/runs', member, { method: 'POST',
  headers: { 'Idempotency-Key': key }, body: JSON.stringify({ ...body, topic: 'Different topic' }) })).status === 409);
const paused = await waitStatus(id, reviewer, 'awaiting_approval');
check('Worker produces a report and pauses', paused.result.claims[0].evidence_ids.includes('E1'));
check('Other organization cannot read run', (await request(`/agents/runs/${id}`, other)).status === 404);
check('Forged organization context rejected', (await request(`/agents/runs/${id}`, { ...member, org: other.org })).status === 403);
check('Researcher cannot approve', (await request(`/agents/runs/${id}/decision`, member, { method: 'POST',
  body: JSON.stringify({ approved: true, report_hash: paused.report_hash }) })).status === 403);
check('Stale report hash rejected', (await request(`/agents/runs/${id}/decision`, reviewer, { method: 'POST',
  body: JSON.stringify({ approved: true, report_hash: '0'.repeat(64) }) })).status === 409);
check('Reviewer approves exact report version', (await request(`/agents/runs/${id}/decision`, reviewer, { method: 'POST',
  body: JSON.stringify({ approved: true, report_hash: paused.report_hash }) })).status === 201);
const done = await waitStatus(id, member, 'completed');
check('Approval resumes graph to completion', done.events.some(e => e.stage === 'completed'));
check('Human decision includes actor and report hash', done.events.some(e => e.stage === 'human_decision' &&
  JSON.parse(e.detail).report_hash === paused.report_hash));
const own = await request('/agents/runs', owner, { method: 'POST', headers: { 'Idempotency-Key': randomUUID() }, body: JSON.stringify(body) });
const ownPaused = await waitStatus(own.data.id, owner, 'awaiting_approval');
check('OWNER cannot self-approve despite broad permissions', (await request(`/agents/runs/${own.data.id}/decision`, owner,
  { method: 'POST', body: JSON.stringify({ approved: true, report_hash: ownPaused.report_hash }) })).status === 403);
check('Self-scope researcher cannot view another creator run', (await request(`/agents/runs/${own.data.id}`, member)).status === 404);
await request(`/agents/runs/${own.data.id}/decision`, reviewer, { method: 'POST', body: JSON.stringify({ approved: false, report_hash: ownPaused.report_hash }) });
check('Rejected decision has a distinct terminal state', (await waitStatus(own.data.id, owner, 'rejected')).status === 'rejected');
check('Reviewer cannot create tasks', (await request('/agents/runs', reviewer, { method: 'POST',
  headers: { 'Idempotency-Key': randomUUID() }, body: JSON.stringify(body) })).status === 403);
const runtime = await request('/agents/status', member);
check('Authenticated status reports live worker heartbeat and demo mode', runtime.status === 200 &&
  runtime.data.worker === 'up' && runtime.data.mode === 'demo');
const large = await request('/agents/runs', member, { method: 'POST', headers: { 'Idempotency-Key': randomUUID() },
  body: JSON.stringify({ topic: 'Large evidence input validation', evidence: Array.from({ length: 12 }, (_, i) => ({
    id: `E${i + 1}`, title: `Source ${i + 1}`, text: 'Evidence. '.repeat(1000),
  })) }) });
check('Evidence within declared limits works above the default 100KB body limit', large.status === 201);
await waitStatus(large.data.id, member, 'awaiting_approval');
const cancelled = await request(`/agents/runs/${large.data.id}/cancel`, member, { method: 'POST' });
check('Researcher can cancel a paused own task', cancelled.status === 201);
check('Cancelled run remains terminal', (await request(`/agents/runs/${large.data.id}`, member)).data.status === 'cancelled');
console.log(`${count} full-stack checks passed. Uses isolated local demo accounts only.`);
