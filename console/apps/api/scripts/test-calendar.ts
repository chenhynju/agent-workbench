import 'reflect-metadata';
import { strict as assert } from 'node:assert';
import { test } from 'node:test';
import { ConfigService } from '@nestjs/config';
import { randomBytes, randomUUID } from 'node:crypto';
import { CalendarService } from '../src/modules/calendar/calendar.service';
import { PrismaService } from '../src/prisma/prisma.service';
import { AgentsService } from '../src/modules/agents/agents.service';
import { createHash } from 'node:crypto';

function fixture(){
 const actions=new Map<string,any>();let writes=0;let lastBody:any;
 const tx={calendarConnection:{findUnique:async()=>({id:'connection',encryptedToken:service.seal({access_token:'synthetic-token',expires:Date.now()+3600000})})},
   calendarAction:{findUnique:async({where}:any)=>actions.get(where.id)||null,findFirst:async({where}:any)=>actions.get(where.id)||null,
     create:async({data}:any)=>{actions.set(data.id,{...data});return data;},updateMany:async({where,data}:any)=>{Object.assign(actions.get(where.id),data);return {count:1};}}};
 const prisma={withOrgUser:async(_org:string,_user:string,callback:Function)=>callback(tx)} as unknown as PrismaService;
 const service=new CalendarService(new ConfigService({CALENDAR_GOOGLE_CLIENT_ID:'synthetic-id',CALENDAR_GOOGLE_CLIENT_SECRET:'synthetic-secret',CALENDAR_ENCRYPTION_KEY:randomBytes(32).toString('base64')}),prisma);
 let outcome='success';
 (service as any).google=async(_token:string,path:string,body:any)=>{
   if(path==='freeBusy')return {ok:true,json:async()=>({calendars:{primary:{busy:[]}}})};
   if(body){writes++;lastBody=body;return outcome==='success'?{ok:true,json:async()=>({...body,organizer:{email:'synthetic@example.test'}})}:{ok:false};}
   return outcome==='success'?{ok:true,json:async()=>({...lastBody,id:path.split('/').pop(),summary:'Synthetic'})}:{ok:false,status:404};
 };
 return {service,actions,writes:()=>writes,body:()=>lastBody,setOutcome:(v:string)=>{outcome=v;}};
}
function event(){return {requestId:randomUUID(),title:'Synthetic meeting',start:new Date(Date.now()+86400000).toISOString(),end:new Date(Date.now()+90000000).toISOString(),timezone:'Asia/Shanghai',attendees:[],description:'',confirmed:true};}
test('calendar encryption is authenticated and OAuth requires same browser',async()=>{const f=fixture();const sealed=f.service.seal({refresh_token:'synthetic-private'});assert.equal(sealed.includes('synthetic-private'),false);assert.equal(f.service.open(sealed).refresh_token,'synthetic-private');assert.throws(()=>f.service.open(sealed.slice(0,-4)+'aaaa'));const auth=f.service.authorize('org','user');const state=new URL(auth.url).searchParams.get('state')!;await assert.rejects(f.service.callback('code',state,'other-browser'));});
test('confirmed same action is reconciled rather than duplicated',async()=>{const f=fixture();const payload=event();const first=await f.service.create('org','user',payload);const second=await f.service.create('org','user',payload);assert.equal(first.status,'succeeded');assert.equal(first.id,second.id);assert.equal(f.writes(),1);await assert.rejects(f.service.create('org','user',{...payload,title:'Different'}));});
test('unknown creation outcome is never blindly redispatched',async()=>{const f=fixture();f.setOutcome('unknown');const payload=event();assert.equal((await f.service.create('org','user',payload)).status,'unknown');assert.equal((await f.service.create('org','user',payload)).status,'unknown');assert.equal(f.writes(),1);});
test('missing confirmation and invalid time window reject before write',async()=>{const f=fixture();await assert.rejects(f.service.create('org','user',{...event(),confirmed:false}));await assert.rejects(f.service.create('org','user',{...event(),end:new Date(Date.now()).toISOString()}));assert.equal(f.writes(),0);});
test('email reminder overrides are explicit and receipt verified without claiming delivery',async()=>{const f=fixture();const payload={...event(),emailReminderMinutes:15};const result=await f.service.create('org','user',payload);assert.deepEqual(f.body().reminders,{useDefault:false,overrides:[{method:'email',minutes:15}]});assert.equal(result.reminder?.verified,true);assert.equal(result.reminder?.minutes,15);assert.equal(result.reminder?.scheduled_at,new Date(Date.parse(payload.start)-900000).toISOString());assert.match(result.reminder?.delivery||'',/不证明/);await assert.rejects(f.service.create('org','user',{...payload,emailReminderMinutes:30}));assert.equal(f.writes(),1);});
test('disabled reminder does not inherit default and invalid/past offsets reject',async()=>{const f=fixture();await f.service.create('org','user',event());assert.deepEqual(f.body().reminders,{useDefault:false,overrides:[]});for(const minutes of [0,-1,1.5,40321])await assert.rejects(f.service.create('org','user',{...event(),emailReminderMinutes:minutes}));await assert.rejects(f.service.create('org','user',{...event(),start:new Date(Date.now()+60000).toISOString(),emailReminderMinutes:15}));assert.equal(f.writes(),1);});
test('upload ticket binds content and cannot authorize a download',async()=>{const service=new AgentsService(new ConfigService({AGENT_BRIDGE_SECRET:'synthetic-secret-at-least-thirty-two-characters'}));const org={organizationId:'org',roleKeys:['OWNER'],perms:[],dataScopes:['ALL']} as any;const file=Buffer.from('synthetic content');const ticket=service.createUploadTicket(org,'user','file.txt',file.length,createHash('sha256').update(file).digest('hex')).ticket;assert.equal(service.verifyUploadTicket(ticket).actor,'user');assert.throws(()=>service.verifyDownloadTicket(ticket));await assert.rejects(service.uploadWithTicket(ticket,Buffer.from('other content')));assert.throws(()=>service.verifyUploadTicket(ticket.slice(0,-2)+'00'));});
test('download ticket binds artifact and expires',()=>{const service=new AgentsService(new ConfigService({AGENT_BRIDGE_SECRET:'synthetic-secret-at-least-thirty-two-characters'}));const org={organizationId:'org',roleKeys:['OWNER'],perms:[],dataScopes:['ALL']} as any;const artifact=randomUUID();const url=service.createDownloadTicket(org,'user',artifact).url;const ticket=new URL(url).searchParams.get('ticket')!;assert.equal(service.verifyDownloadTicket(ticket).artifactId,artifact);assert.throws(()=>service.verifyUploadTicket(ticket));const now=Date.now;try{Date.now=()=>now()+120000;assert.throws(()=>service.verifyDownloadTicket(ticket));}finally{Date.now=now;}});
