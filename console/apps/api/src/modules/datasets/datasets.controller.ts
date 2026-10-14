import { Body, Controller, Get, Param, ParseUUIDPipe, Post, Query, UseGuards } from '@nestjs/common';
import { CurrentOrg, OrgContext } from '../../common/decorators/current-org.decorator';
import { CurrentUser } from '../../common/decorators/current-user.decorator';
import { RequirePermissions } from '../../common/decorators/permissions.decorator';
import { OrgContextGuard } from '../../common/guards/org-context.guard';
import { PermissionsGuard } from '../../common/guards/permissions.guard';
import { AgentsService } from '../agents/agents.service';
import { DatasetQueryDto, GovernanceDto, RetentionDto } from './datasets.dto';

@Controller('datasets')
@UseGuards(OrgContextGuard, PermissionsGuard)
export class DatasetsController {
  constructor(private readonly agents: AgentsService) {}

  @Get(':id/retention') @RequirePermissions('datasets:read')
  retention(@Param('id', new ParseUUIDPipe()) id: string, @CurrentOrg() org: OrgContext, @CurrentUser() me: { id: string }) {
    return this.agents.request(org, me.id, 'GET', `/api/workbench/datasets/${id}/retention`);
  }

  @Post(':id/retention') @RequirePermissions('datasets:manage')
  saveRetention(@Param('id', new ParseUUIDPipe()) id: string, @Body() body: RetentionDto, @CurrentOrg() org: OrgContext, @CurrentUser() me: { id: string }) {
    return this.agents.request(org, me.id, 'POST', `/api/workbench/datasets/${id}/retention`, body);
  }

  @Get() @RequirePermissions('datasets:read')
  list(@Query() query: DatasetQueryDto, @CurrentOrg() org: OrgContext, @CurrentUser() me: { id: string }) {
    const params = new URLSearchParams();
    if (query.limit !== undefined) params.set('limit', String(query.limit));
    if (query.cursor) params.set('cursor', query.cursor);
    if (query.run_id) params.set('run_id', query.run_id);
    return this.agents.request(org, me.id, 'GET', '/api/workbench/datasets', undefined, undefined, undefined, params);
  }

  @Get(':id') @RequirePermissions('datasets:read')
  detail(@Param('id', new ParseUUIDPipe()) id: string, @CurrentOrg() org: OrgContext, @CurrentUser() me: { id: string }) {
    return this.agents.request(org, me.id, 'GET', `/api/workbench/datasets/${id}`);
  }

  @Get(':id/governance') @RequirePermissions('datasets:read')
  governance(@Param('id', new ParseUUIDPipe()) id: string, @CurrentOrg() org: OrgContext, @CurrentUser() me: { id: string }) {
    return this.agents.request(org, me.id, 'GET', `/api/workbench/datasets/${id}/governance`);
  }

  @Post(':id/governance') @RequirePermissions('datasets:manage')
  saveGovernance(@Param('id', new ParseUUIDPipe()) id: string, @Body() body: GovernanceDto, @CurrentOrg() org: OrgContext, @CurrentUser() me: { id: string }) {
    return this.agents.request(org, me.id, 'POST', `/api/workbench/datasets/${id}/governance`, body);
  }
}
