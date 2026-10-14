import { Body, Controller, Get, Headers, Param, ParseUUIDPipe, Post, Res, UploadedFile, UseGuards, UseInterceptors, BadRequestException } from '@nestjs/common';
import { FileInterceptor } from '@nestjs/platform-express';
import { Response } from 'express';
import { z } from 'zod';
import { CurrentOrg, OrgContext } from '../../common/decorators/current-org.decorator';
import { CurrentUser } from '../../common/decorators/current-user.decorator';
import { RequirePermissions } from '../../common/decorators/permissions.decorator';
import { OrgContextGuard } from '../../common/guards/org-context.guard';
import { PermissionsGuard } from '../../common/guards/permissions.guard';
import { AgentsService } from './agents.service';

const taskSchema = z.object({ goal: z.string().min(3).max(6000), kind: z.enum(['office','analysis','pdf','minutes','vba']),
  assets: z.array(z.string().uuid()).max(5).default([]), outputs: z.array(z.enum(['docx','xlsx','pptx','charts','markdown','vba','ics'])).min(1).max(7),
  context: z.string().max(30000).default(''), parent_id: z.string().uuid().nullable().optional(), timezone: z.string().max(100).default('Asia/Shanghai'), provider:z.enum(['default','deepseek','qwen','chatglm','custom']).nullable().optional() }).strict();

@Controller('workbench')
@UseGuards(OrgContextGuard, PermissionsGuard)
export class WorkbenchController {
  constructor(private readonly agents: AgentsService) {}
  @Get('usage/:month') @RequirePermissions('agent:read')
  usage(@Param('month') month:string,@CurrentOrg() org:OrgContext,@CurrentUser() me:{id:string}){return this.agents.request(org,me.id,'GET',`/api/workbench/usage/${month}`);}
  @Post('upload-ticket') @RequirePermissions('agent:create')
  ticket(@Body() body:{name:string;size:number;digest:string},@CurrentOrg() org:OrgContext,@CurrentUser() me:{id:string}){return this.agents.createUploadTicket(org,me.id,body.name,body.size,body.digest);}
  @Post('download-ticket') @RequirePermissions('agent:read')
  downloadTicket(@Body() body:{artifactId:string},@CurrentOrg() org:OrgContext,@CurrentUser() me:{id:string}){return this.agents.createDownloadTicket(org,me.id,body.artifactId);}
  @Get('capabilities') @RequirePermissions('agent:read')
  capabilities(@CurrentOrg() org: OrgContext, @CurrentUser() me: {id:string}) { return this.agents.request(org, me.id, 'GET', '/api/workbench/capabilities'); }
  @Get('assets') @RequirePermissions('agent:read')
  assets(@CurrentOrg() org: OrgContext, @CurrentUser() me: {id:string}) { return this.agents.request(org, me.id, 'GET', '/api/workbench/assets'); }
  @Post('assets') @RequirePermissions('agent:create')
  @UseInterceptors(FileInterceptor('file', { limits: { fileSize: 10_000_000, files: 1 } }))
  upload(@UploadedFile() file: {originalname:string;buffer:Buffer}, @CurrentOrg() org: OrgContext, @CurrentUser() me:{id:string}) {
    if (!file) throw new BadRequestException('请选择文件');
    return this.agents.request(org, me.id, 'POST', '/api/workbench/assets', { name: file.originalname, content: file.buffer.toString('base64') });
  }
  @Post('tasks') @RequirePermissions('agent:create')
  create(@Body() body: unknown, @Headers('idempotency-key') key:string, @CurrentOrg() org:OrgContext,@CurrentUser() me:{id:string}) {
    const parsed = taskSchema.safeParse(body);
    if (!parsed.success || !key) throw new BadRequestException('请检查任务输入和幂等标识');
    return this.agents.request(org, me.id, 'POST', '/api/workbench/tasks', parsed.data, key);
  }
  @Get('tasks') @RequirePermissions('agent:read')
  tasks(@CurrentOrg() org:OrgContext,@CurrentUser() me:{id:string}) {return this.agents.request(org, me.id, 'GET', '/api/workbench/tasks');}
  @Get('tasks/:id') @RequirePermissions('agent:read')
  detail(@Param('id',new ParseUUIDPipe()) id:string,@CurrentOrg() org:OrgContext,@CurrentUser() me:{id:string}) {return this.agents.request(org, me.id, 'GET', `/api/workbench/tasks/${id}`);}
  @Post('tasks/:id/cancel') @RequirePermissions('agent:manage')
  cancel(@Param('id',new ParseUUIDPipe()) id:string,@CurrentOrg() org:OrgContext,@CurrentUser() me:{id:string}) {return this.agents.request(org, me.id, 'POST', `/api/workbench/tasks/${id}/cancel`);}
  @Get('artifacts/:id') @RequirePermissions('agent:read')
  async download(@Param('id',new ParseUUIDPipe()) id:string,@CurrentOrg() org:OrgContext,@CurrentUser() me:{id:string},@Res() res:Response) {
    const data = await this.agents.request(org, me.id, 'GET', `/api/workbench/artifacts/${id}`);
    res.setHeader('Content-Type', data.mime || 'application/octet-stream');
    res.setHeader('Content-Disposition', `attachment; filename*=UTF-8''${encodeURIComponent(data.name)}`);
    res.setHeader('Cache-Control', 'private, no-store');
    res.send(Buffer.from(data.content, 'base64'));
  }
}
