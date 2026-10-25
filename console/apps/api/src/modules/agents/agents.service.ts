import { BadGatewayException, BadRequestException, HttpException, Injectable, ServiceUnavailableException } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { createHash, createHmac, randomUUID, timingSafeEqual } from 'node:crypto';
import { OrgContext } from '../../common/decorators/current-org.decorator';
import { hasPermission } from '../../common/util/perms';
import { requestContext } from '../../common/services/structured-logger.service';

export function signAgentRequest(secret: string, method: string, path: string, body: string, context: string) {
  const digest = createHash('sha256').update(body).digest('hex');
  return createHmac('sha256', secret).update([method, path, digest, context].join('\n')).digest('hex');
}

@Injectable()
export class AgentsService {
  constructor(private readonly config: ConfigService) {}

  createUploadTicket(org:OrgContext,actor:string,name:string,size:number,digest:string){
    if(typeof name!=='string'||!name||name.length>200||!Number.isSafeInteger(size)||size<1||size>10_000_000||typeof digest!=='string'||!/^[a-f0-9]{64}$/.test(digest))throw new BadRequestException('上传文件参数无效');
    if(this.config.get<string>('AGENT_BRIDGE_SECRET','').length<32)throw new ServiceUnavailableException('上传服务尚未配置');
    const claims={org,actor,name,size,digest,expires:Math.floor(Date.now()/1000)+60,nonce:randomUUID(),purpose:'file-upload'};
    const payload=Buffer.from(JSON.stringify(claims)).toString('base64url');
    const signature=createHmac('sha256',this.config.get<string>('AGENT_BRIDGE_SECRET','')).update(payload).digest('hex');
    const base=this.config.get<string>('WORKBENCH_PUBLIC_API_URL',process.env.NODE_ENV==='production'?'https://api-agent.purelamp.uk':'http://127.0.0.1:3101');
    return {ticket:payload+'.'+signature,url:base+'/api/v1/workbench/direct-upload'};
  }
  verifyUploadTicket(ticket:string){
    if(this.config.get<string>('AGENT_BRIDGE_SECRET','').length<32)throw new ServiceUnavailableException('上传服务尚未配置');
    if(!ticket||ticket.length>16000)throw new BadRequestException('上传授权无效');
    const [payload,signature]=ticket.split('.');const expected=createHmac('sha256',this.config.get<string>('AGENT_BRIDGE_SECRET','')).update(payload||'').digest('hex');
    if(signature?.length!==expected.length||!timingSafeEqual(Buffer.from(signature),Buffer.from(expected)))throw new BadRequestException('上传签名无效');
    const claims=JSON.parse(Buffer.from(payload,'base64url').toString());
    if(claims.purpose!=='file-upload'||claims.expires<=Math.floor(Date.now()/1000)||claims.expires>Math.floor(Date.now()/1000)+65)throw new BadRequestException('上传授权已过期');
    return claims;
  }
  async uploadWithTicket(ticket:string,file:Buffer){
    const c=this.verifyUploadTicket(ticket);if(file.length!==c.size||createHash('sha256').update(file).digest('hex')!==c.digest)throw new BadRequestException('文件内容与上传授权不匹配');
    const context=Buffer.from(JSON.stringify({tenant:c.org.organizationId,actor:c.actor,scopes:['agent:create'],visibility:c.org.dataScopes.includes('ALL')?'all':'self',expires:c.expires,nonce:c.nonce})).toString('base64url');
    return this.request(c.org,c.actor,'POST','/api/workbench/assets',{name:c.name,content:file.toString('base64')},undefined,context);
  }
  createDownloadTicket(org:OrgContext,actor:string,artifactId:string){
    if(!/^[a-f0-9-]{36}$/.test(artifactId))throw new BadRequestException('成果标识无效');
    if(this.config.get<string>('AGENT_BRIDGE_SECRET','').length<32)throw new ServiceUnavailableException('下载服务尚未配置');
    const claims={org,actor,artifactId,expires:Math.floor(Date.now()/1000)+60,nonce:randomUUID(),purpose:'file-download'};
    const payload=Buffer.from(JSON.stringify(claims)).toString('base64url');const signature=createHmac('sha256',this.config.get<string>('AGENT_BRIDGE_SECRET','')).update(payload).digest('hex');
    const base=this.config.get<string>('WORKBENCH_PUBLIC_API_URL',process.env.NODE_ENV==='production'?'https://api-agent.purelamp.uk':'http://127.0.0.1:3101');
    return {url:`${base}/api/v1/workbench/direct-download?ticket=${encodeURIComponent(payload+'.'+signature)}`};
  }
  verifyDownloadTicket(ticket:string){
    if(this.config.get<string>('AGENT_BRIDGE_SECRET','').length<32)throw new ServiceUnavailableException('下载服务尚未配置');
    if(!ticket||ticket.length>16000)throw new BadRequestException('下载授权无效');
    const [payload,signature]=ticket.split('.');const expected=createHmac('sha256',this.config.get<string>('AGENT_BRIDGE_SECRET','')).update(payload||'').digest('hex');
    if(signature?.length!==expected.length||!timingSafeEqual(Buffer.from(signature),Buffer.from(expected)))throw new BadRequestException('下载签名无效');
    const c=JSON.parse(Buffer.from(payload,'base64url').toString());if(c.purpose!=='file-download'||c.expires<=Math.floor(Date.now()/1000)||c.expires>Math.floor(Date.now()/1000)+65)throw new BadRequestException('下载授权已过期');return c;
  }
  async downloadWithTicket(ticket:string){
    const c=this.verifyDownloadTicket(ticket);const context=Buffer.from(JSON.stringify({tenant:c.org.organizationId,actor:c.actor,scopes:['agent:read'],visibility:c.org.dataScopes.includes('ALL')?'all':'self',expires:c.expires,nonce:c.nonce})).toString('base64url');
    return this.request(c.org,c.actor,'GET',`/api/workbench/artifacts/${c.artifactId}`,undefined,undefined,context);
  }
  async request(org: OrgContext, actor: string, method: 'GET' | 'POST', path: string, payload?: unknown, key?: string, contextOverride?:string, query?: URLSearchParams, binary=false) {
    const datasetPath = /^\/api\/workbench\/datasets(?:\/[a-f0-9-]{36})?$/.test(path) && method === 'GET';
    const governancePath = /^\/api\/workbench\/datasets\/[a-f0-9-]{36}\/(?:governance|retention)$/.test(path);
    if (query && (!datasetPath || path !== '/api/workbench/datasets' || [...query.keys()].some(k => !['limit', 'cursor', 'run_id'].includes(k)))) {
      throw new BadRequestException('未允许的查询参数');
    }
    if (!/^\/api\/(status|operations|runs(?:\/[a-f0-9-]{36}(?:\/(?:decision|cancel|retry))?)?|workbench\/(?:capabilities|usage\/\d{4}-\d{2}|assets|data-plans(?:\/[a-f0-9-]{36}(?:\/(?:revise|confirm))?)?|tasks(?:\/[a-f0-9-]{36}(?:\/cancel)?)?|artifacts\/[a-f0-9-]{36}))$/.test(path)) {
      const experimentPath = /^\/api\/workbench\/experiments\/(?:proposals(?:\/[a-f0-9-]{36}(?:\/reports\/(?:workbook\.xlsx|document\.docx|presentation\.pptx|report\.md))?)?|capabilities|datasets\/[a-f0-9-]{36}|plans(?:\/[a-f0-9-]{36}(?:\/(?:revise|confirm))?)?|jobs(?:\/[a-f0-9-]{36}(?:\/(?:cancel|finalize|predict|report|archive|replay))?)?)$/.test(path);
      if (!datasetPath && !governancePath && !experimentPath) throw new BadRequestException('未允许的 Agent 接口');
    }
    const secret = this.config.get<string>('AGENT_BRIDGE_SECRET', '');
    if (secret.length < 32) throw new ServiceUnavailableException('Agent 服务尚未配置');
    const base = this.config.get<string>('AGENT_SERVICE_URL', 'http://127.0.0.1:8080');
    const parsed = new URL(base);
    const internal = this.config.get<string>('AGENT_TRUSTED_INTERNAL_HOSTS', '').split(',');
    if (parsed.protocol !== 'https:' && !['127.0.0.1', 'localhost', ...internal].includes(parsed.hostname)) {
      throw new ServiceUnavailableException('Agent 服务必须使用 HTTPS 或本机地址');
    }
    const granted = org.roleKeys.includes('OWNER') ? ['*'] : org.perms;
    const scopes = ['agent:read', 'agent:create', 'agent:approve', 'agent:manage', 'agent:observe', 'datasets:read', 'datasets:manage', 'experiments:read', 'experiments:plan', 'experiments:train', 'experiments:manage'].filter(p => hasPermission(granted, p));
    const context = contextOverride || Buffer.from(JSON.stringify({ tenant: org.organizationId, actor, scopes,
      visibility: org.dataScopes.includes('ALL') ? 'all' : 'self',
      trace_id: requestContext.getStore()?.traceId, request_key: key || '', expires: Math.floor(Date.now() / 1000) + 60, nonce: randomUUID(),
    })).toString('base64url');
    const body = payload === undefined ? '' : JSON.stringify(payload);
    if (key && !/^[a-zA-Z0-9_-]{8,100}$/.test(key)) throw new BadRequestException('无效的幂等请求标识');
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), path === '/api/workbench/assets' ? 60_000 : 12_000);
    try {
      const target = new URL(path, base);
      if (query) target.search = query.toString();
      const response = await fetch(target, { method, redirect: 'error', signal: controller.signal,
        headers: { 'Content-Type': 'application/json', 'x-agent-context': context,
          'x-agent-signature': signAgentRequest(secret, method, datasetPath ? target.pathname + target.search : path, body, context),
          ...(key ? { 'Idempotency-Key': key } : {}) },
        ...(body ? { body } : {}),
      });
      if(binary&&response.ok){
        if(method!=='GET'||!/^\/api\/workbench\/experiments\/(?:jobs\/[a-f0-9-]{36}\/archive|proposals\/[a-f0-9-]{36}\/reports\/(?:workbook\.xlsx|document\.docx|presentation\.pptx|report\.md))$/.test(path))throw new BadRequestException('未允许的实验下载');
        const size=Number(response.headers.get('content-length')||'0');if(size>20_000_000)throw new BadGatewayException('实验包超出下载限制');
        const bytes=Buffer.from(await response.arrayBuffer());if(bytes.length>20_000_000)throw new BadGatewayException('实验包超出下载限制');
        return {bytes,contentType:response.headers.get('content-type')||'application/octet-stream'};
      }
      const result = await response.json();
      if (!response.ok) {
        // A verified one-use file ticket can reach the execution service once.
        // Preserve the replay denial as a definitive client conflict, not a 502
        // that encourages retry. Other internal authentication failures remain 502.
        if (contextOverride && response.status === 401 && result?.detail === 'Replayed internal request') {
          throw new HttpException('文件授权已使用，请重新申请后再试', 409);
        }
        const messages: Record<number, string> = { 401: 'Agent 内部认证失败', 403: '权限不足，或不能审批自己的任务',
          404: '任务不存在或无权查看', 409: '任务状态或报告版本已改变，请刷新', 410: '数据版本已退役，不能继续使用', 422: '输入数据不符合要求', 429: '任务队列已满' };
        throw new HttpException(messages[response.status] ?? 'Agent 执行服务暂不可用',
          [403, 404, 409, 410, 422, 429].includes(response.status) ? response.status : 502);
      }
      return result;
    } catch (error) {
      if (error instanceof HttpException) throw error;
      throw new BadGatewayException('Agent 服务连接失败或超时，请稍后重试');
    } finally {
      clearTimeout(timer);
    }
  }
}
