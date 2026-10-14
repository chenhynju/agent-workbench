import { Body, Controller, Get, Headers, Param, ParseUUIDPipe, Post, UseGuards, BadRequestException } from '@nestjs/common';
import { CurrentOrg, OrgContext } from '../../common/decorators/current-org.decorator';
import { CurrentUser } from '../../common/decorators/current-user.decorator';
import { RequirePermissions } from '../../common/decorators/permissions.decorator';
import { OrgContextGuard } from '../../common/guards/org-context.guard';
import { PermissionsGuard } from '../../common/guards/permissions.guard';
import { CreateAgentRunDto, AgentDecisionDto } from './agents.dto';
import { AgentsService } from './agents.service';

@Controller('agents')
@UseGuards(OrgContextGuard, PermissionsGuard)
export class AgentsController {
  constructor(private readonly agents: AgentsService) {}

  @Get('status') @RequirePermissions('agent:read')
  status(@CurrentOrg() org: OrgContext, @CurrentUser() me: { id: string }) {
    return this.agents.request(org, me.id, 'GET', '/api/status');
  }

  @Get('operations') @RequirePermissions('agent:observe')
  operations(@CurrentOrg() org: OrgContext, @CurrentUser() me: { id: string }) {
    return this.agents.request(org, me.id, 'GET', '/api/operations');
  }

  @Get('runs') @RequirePermissions('agent:read')
  list(@CurrentOrg() org: OrgContext, @CurrentUser() me: { id: string }) {
    return this.agents.request(org, me.id, 'GET', '/api/runs');
  }

  @Post('runs') @RequirePermissions('agent:create')
  create(@Body() body: CreateAgentRunDto, @Headers('idempotency-key') key: string,
    @CurrentOrg() org: OrgContext, @CurrentUser() me: { id: string }) {
    if (!key) throw new BadRequestException('缺少幂等请求标识');
    return this.agents.request(org, me.id, 'POST', '/api/runs', body, key);
  }

  @Get('runs/:id') @RequirePermissions('agent:read')
  detail(@Param('id', new ParseUUIDPipe()) id: string, @CurrentOrg() org: OrgContext, @CurrentUser() me: { id: string }) {
    return this.agents.request(org, me.id, 'GET', `/api/runs/${id}`);
  }

  @Post('runs/:id/decision') @RequirePermissions('agent:approve')
  decide(@Param('id', new ParseUUIDPipe()) id: string, @Body() body: AgentDecisionDto,
    @CurrentOrg() org: OrgContext, @CurrentUser() me: { id: string }) {
    return this.agents.request(org, me.id, 'POST', `/api/runs/${id}/decision`, body);
  }

  @Post('runs/:id/cancel') @RequirePermissions('agent:manage')
  cancel(@Param('id', new ParseUUIDPipe()) id: string, @CurrentOrg() org: OrgContext, @CurrentUser() me: { id: string }) {
    return this.agents.request(org, me.id, 'POST', `/api/runs/${id}/cancel`);
  }

  @Post('runs/:id/retry') @RequirePermissions('agent:manage')
  retry(@Param('id', new ParseUUIDPipe()) id: string, @CurrentOrg() org: OrgContext, @CurrentUser() me: { id: string }) {
    return this.agents.request(org, me.id, 'POST', `/api/runs/${id}/retry`);
  }
}
