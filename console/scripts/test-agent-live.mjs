import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {writeFileSync} from 'node:fs';
const base='http://127.0.0.1:3100/api/v1';
async function request(path,session,options={}){const response=await fetch(base+path,{...options,headers:{'Content-Type':'application/json',...(session?{Authorization:'Bearer '+session.token,'x-organization-id':session.org}:{}),...options.headers}});return {status:response.status,data:await response.json()};}
async function login(email){const auth=await request('/auth/login',null,{method:'POST',body:JSON.stringify({email,password:'12345678'})});assert.equal(auth.status,201);const session={token:auth.data.accessToken};const me=await request('/users/me',session);session.org=me.data.organizations[0].id;return session;}
async function wait(id,session,status){for(let i=0;i<120;i++){const r=await request('/agents/runs/'+id,session);assert.equal(r.status,200);if(r.data.status===status)return r.data;if(r.data.status==='failed')throw new Error(r.data.error);await new Promise(resolve=>setTimeout(resolve,1000));}throw new Error('Timeout');}
const member=await login('member@acme.dev');const reviewer=await login('reviewer@acme.dev');
const status=await request('/agents/status',member);assert.equal(status.data.mode,'live');assert.equal(status.data.storage,'postgresql');
const run=await request('/agents/runs',member,{method:'POST',headers:{'Idempotency-Key':randomUUID()},body:JSON.stringify({topic:'真实模型生产验收：说明独立审批和任务恢复的要求',provider:'default',evidence:[{id:'E1',title:'合成验收规范',text:'团队报告必须由创建者之外的审批者核对证据后批准。任务状态需要持久化，服务重启后仍能恢复人工审批后的执行。'}]})});assert.equal(run.status,201);
const paused=await wait(run.data.id,member,'awaiting_approval');assert.ok(paused.model_calls.length>=4);assert.ok(paused.model_calls.every(c=>c.status==='succeeded' && c.input_tokens>0 && c.output_tokens>0));assert.ok(paused.usage.charged_tokens>0);assert.ok(paused.result.claims.every(c=>c.evidence_ids.every(id=>id==='E1')));
const decision=await request('/agents/runs/'+run.data.id+'/decision',reviewer,{method:'POST',body:JSON.stringify({approved:true,report_hash:paused.report_hash})});assert.equal(decision.status,201);
const completed=await wait(run.data.id,member,'completed');writeFileSync('C:/Users/chenh/Documents/Codex/2026-10-11/zai/outputs/生产升级真实调用验收.json',JSON.stringify({run_id:completed.id,status:completed.status,report:completed.result,usage:completed.usage,model_calls:completed.model_calls},null,2));
console.log('Live full-stack verification passed: PostgreSQL, four role calls, usage ledger, citation validation, separate approval and completion. Run '+completed.id);
