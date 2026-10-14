import { Body, Controller, Get, Headers, Param, ParseUUIDPipe, Post, StreamableFile, UseGuards } from '@nestjs/common';
import { CurrentOrg, OrgContext } from '../../common/decorators/current-org.decorator';
import { CurrentUser } from '../../common/decorators/current-user.decorator';
import { RequirePermissions } from '../../common/decorators/permissions.decorator';
import { OrgContextGuard } from '../../common/guards/org-context.guard';
import { PermissionsGuard } from '../../common/guards/permissions.guard';
import { AgentsService } from '../agents/agents.service';
import { ExperimentArchiveDto, ExperimentConfirmationDto, ExperimentFinalizeDto, ExperimentPlanDto, ExperimentPredictDto, ExperimentProposalDto, ExperimentRevisionDto, ExperimentTrainingDto } from './experiments.dto';

@Controller('experiments')
@UseGuards(OrgContextGuard, PermissionsGuard)
export class ExperimentsController {
  constructor(private readonly agents: AgentsService) {}
  @Post('proposals') @RequirePermissions('experiments:plan')
  propose(@Body() body:ExperimentProposalDto, @Headers('idempotency-key') key:string, @CurrentOrg() org:OrgContext, @CurrentUser() me:{id:string}) { return this.agents.request(org,me.id,'POST','/api/workbench/experiments/proposals',body,key); }
  @Get('proposals/:id') @RequirePermissions('experiments:read')
  proposal(@Param('id',new ParseUUIDPipe()) id:string, @CurrentOrg() org:OrgContext, @CurrentUser() me:{id:string}) { return this.agents.request(org,me.id,'GET',`/api/workbench/experiments/proposals/${id}`); }
  @Get('capabilities') @RequirePermissions('experiments:read')
  capabilities(@CurrentOrg() org: OrgContext, @CurrentUser() me: {id:string}) { return this.agents.request(org, me.id, 'GET', '/api/workbench/experiments/capabilities'); }
  @Get('datasets/:id') @RequirePermissions('experiments:read')
  metadata(@Param('id', new ParseUUIDPipe()) id:string, @CurrentOrg() org: OrgContext, @CurrentUser() me:{id:string}) { return this.agents.request(org,me.id,'GET',`/api/workbench/experiments/datasets/${id}`); }
  @Post('plans') @RequirePermissions('experiments:plan')
  create(@Body() body:ExperimentPlanDto, @Headers('idempotency-key') key:string, @CurrentOrg() org:OrgContext, @CurrentUser() me:{id:string}) { return this.agents.request(org,me.id,'POST','/api/workbench/experiments/plans',body,key); }
  @Get('plans/:id') @RequirePermissions('experiments:read')
  plan(@Param('id', new ParseUUIDPipe()) id:string, @CurrentOrg() org:OrgContext, @CurrentUser() me:{id:string}) { return this.agents.request(org,me.id,'GET',`/api/workbench/experiments/plans/${id}`); }
  @Post('plans/:id/revise') @RequirePermissions('experiments:plan')
  revise(@Param('id',new ParseUUIDPipe()) id:string,@Body() body:ExperimentRevisionDto,@CurrentOrg() org:OrgContext,@CurrentUser() me:{id:string}) {return this.agents.request(org,me.id,'POST',`/api/workbench/experiments/plans/${id}/revise`,body);}
  @Post('plans/:id/confirm') @RequirePermissions('experiments:plan')
  confirm(@Param('id',new ParseUUIDPipe()) id:string,@Body() body:ExperimentConfirmationDto,@CurrentOrg() org:OrgContext,@CurrentUser() me:{id:string}) {return this.agents.request(org,me.id,'POST',`/api/workbench/experiments/plans/${id}/confirm`,body);}
  @Post('jobs') @RequirePermissions('experiments:train')
  train(@Body() body:ExperimentTrainingDto,@Headers('idempotency-key') key:string,@CurrentOrg() org:OrgContext,@CurrentUser() me:{id:string}) {return this.agents.request(org,me.id,'POST','/api/workbench/experiments/jobs',body,key);}
  @Get('jobs') @RequirePermissions('experiments:read')
  jobs(@CurrentOrg() org:OrgContext,@CurrentUser() me:{id:string}) {return this.agents.request(org,me.id,'GET','/api/workbench/experiments/jobs');}
  @Get('jobs/:id') @RequirePermissions('experiments:read')
  detail(@Param('id',new ParseUUIDPipe()) id:string,@CurrentOrg() org:OrgContext,@CurrentUser() me:{id:string}) {return this.agents.request(org,me.id,'GET',`/api/workbench/experiments/jobs/${id}`);}
  @Post('jobs/:id/cancel') @RequirePermissions('experiments:manage')
  cancel(@Param('id',new ParseUUIDPipe()) id:string,@CurrentOrg() org:OrgContext,@CurrentUser() me:{id:string}) {return this.agents.request(org,me.id,'POST',`/api/workbench/experiments/jobs/${id}/cancel`);}
  @Post('jobs/:id/finalize') @RequirePermissions('experiments:train')
  finalize(@Param('id',new ParseUUIDPipe()) id:string,@Body() body:ExperimentFinalizeDto,@Headers('idempotency-key') key:string,@CurrentOrg() org:OrgContext,@CurrentUser() me:{id:string}) {return this.agents.request(org,me.id,'POST',`/api/workbench/experiments/jobs/${id}/finalize`,body,key);}
  @Post('jobs/:id/predict') @RequirePermissions('experiments:train')
  predict(@Param('id',new ParseUUIDPipe()) id:string,@Body() body:ExperimentPredictDto,@Headers('idempotency-key') key:string,@CurrentOrg() org:OrgContext,@CurrentUser() me:{id:string}) {return this.agents.request(org,me.id,'POST',`/api/workbench/experiments/jobs/${id}/predict`,body,key);}
  @Post('jobs/:id/report') @RequirePermissions('experiments:plan')
  report(@Param('id',new ParseUUIDPipe()) id:string,@Headers('idempotency-key') key:string,@CurrentOrg() org:OrgContext,@CurrentUser() me:{id:string}) {return this.agents.request(org,me.id,'POST',`/api/workbench/experiments/jobs/${id}/report`,undefined,key);}
  @Post('jobs/:id/archive') @RequirePermissions('experiments:manage')
  archive(@Param('id',new ParseUUIDPipe()) id:string,@Body() body:ExperimentArchiveDto,@Headers('idempotency-key') key:string,@CurrentOrg() org:OrgContext,@CurrentUser() me:{id:string}) {return this.agents.request(org,me.id,'POST',`/api/workbench/experiments/jobs/${id}/archive`,body,key);}
  @Post('jobs/:id/replay') @RequirePermissions('experiments:train')
  replay(@Param('id',new ParseUUIDPipe()) id:string,@Headers('idempotency-key') key:string,@CurrentOrg() org:OrgContext,@CurrentUser() me:{id:string}) {return this.agents.request(org,me.id,'POST',`/api/workbench/experiments/jobs/${id}/replay`,undefined,key);}
  @Get('jobs/:id/archive') @RequirePermissions('experiments:read')
  async downloadArchive(@Param('id',new ParseUUIDPipe()) id:string,@CurrentOrg() org:OrgContext,@CurrentUser() me:{id:string}) {const result=await this.agents.request(org,me.id,'GET',`/api/workbench/experiments/jobs/${id}/archive`,undefined,undefined,undefined,undefined,true);return new StreamableFile(result.bytes,{type:result.contentType,disposition:`attachment; filename="experiment-${id}.zip"`});}
  @Get('proposals/:id/reports/:name') @RequirePermissions('experiments:read')
  async downloadReport(@Param('id',new ParseUUIDPipe()) id:string,@Param('name') name:string,@CurrentOrg() org:OrgContext,@CurrentUser() me:{id:string}) {const result=await this.agents.request(org,me.id,'GET',`/api/workbench/experiments/proposals/${id}/reports/${name}`,undefined,undefined,undefined,undefined,true);return new StreamableFile(result.bytes,{type:result.contentType,disposition:`attachment; filename="${name}"`});}
}
