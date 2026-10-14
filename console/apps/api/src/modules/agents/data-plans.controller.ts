import { BadRequestException, Body, Controller, Get, Headers, Param, ParseUUIDPipe, Post, UseGuards } from '@nestjs/common';
import { z } from 'zod';
import { CurrentOrg, OrgContext } from '../../common/decorators/current-org.decorator';
import { CurrentUser } from '../../common/decorators/current-user.decorator';
import { RequirePermissions } from '../../common/decorators/permissions.decorator';
import { OrgContextGuard } from '../../common/guards/org-context.guard';
import { PermissionsGuard } from '../../common/guards/permissions.guard';
import { AgentsService } from './agents.service';

const requestSchema = z.object({goal:z.string().min(3).max(6000),context:z.string().max(30000).default(''),
  assets:z.array(z.string().uuid()).min(1).max(5),kind:z.literal('analysis'),outputs:z.tuple([z.literal('xlsx')]),
  parent_id:z.string().uuid().nullable().optional(),timezone:z.string().max(100).default('Asia/Shanghai'),
  provider:z.enum(['default','deepseek','qwen','chatglm','custom']).nullable().optional()}).strict();

@Controller('workbench/data-plans')
@UseGuards(OrgContextGuard, PermissionsGuard)
export class DataPlansController {
  constructor(private readonly agents:AgentsService){}
  @Post() @RequirePermissions('agent:create')
  create(@Body() body:unknown,@Headers('idempotency-key') key:string,@CurrentOrg() org:OrgContext,@CurrentUser() me:{id:string}){
    const parsed=requestSchema.safeParse(body);if(!parsed.success||!key)throw new BadRequestException('请检查清洗输入与幂等标识');
    return this.agents.request(org,me.id,'POST','/api/workbench/data-plans',parsed.data,key);
  }
  @Get(':id') @RequirePermissions('agent:read')
  detail(@Param('id',new ParseUUIDPipe()) id:string,@CurrentOrg() org:OrgContext,@CurrentUser() me:{id:string}){
    return this.agents.request(org,me.id,'GET',`/api/workbench/data-plans/${id}`);
  }
  @Post(':id/revise') @RequirePermissions('agent:create')
  revise(@Param('id',new ParseUUIDPipe()) id:string,@Body() body:unknown,@CurrentOrg() org:OrgContext,@CurrentUser() me:{id:string}){
    const parsed=z.object({revision:z.number().int().positive(),plan:z.record(z.unknown())}).strict().safeParse(body);
    if(!parsed.success||JSON.stringify(parsed.data).length>100000)throw new BadRequestException('请检查方案内容');
    return this.agents.request(org,me.id,'POST',`/api/workbench/data-plans/${id}/revise`,parsed.data);
  }
  @Post(':id/confirm') @RequirePermissions('agent:create')
  confirm(@Param('id',new ParseUUIDPipe()) id:string,@Body() body:unknown,@CurrentOrg() org:OrgContext,@CurrentUser() me:{id:string}){
    const parsed=z.object({revision:z.number().int().positive(),plan_hash:z.string().regex(/^[a-f0-9]{64}$/)}).strict().safeParse(body);
    if(!parsed.success)throw new BadRequestException('请重新加载并确认最新方案');
    return this.agents.request(org,me.id,'POST',`/api/workbench/data-plans/${id}/confirm`,parsed.data);
  }
}
