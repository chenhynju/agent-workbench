import { Controller, Get, Query, UseGuards } from '@nestjs/common';
import { OrgContextGuard } from '../../common/guards/org-context.guard';
import { PermissionsGuard } from '../../common/guards/permissions.guard';
import { RequirePermissions } from '../../common/decorators/permissions.decorator';
import { CurrentOrg, OrgContext } from '../../common/decorators/current-org.decorator';
import { UsageService } from './usage.service';

@Controller('usage')
@UseGuards(OrgContextGuard, PermissionsGuard)
export class UsageController {
  constructor(private readonly usage: UsageService) {}

  /** 月度汇总（配额进度 / 按模型 / 按天） */
  @Get('summary')
  @RequirePermissions('usage:list')
  summary(@CurrentOrg() org: OrgContext, @Query('month') month?: string) {
    return this.usage.summary(org.organizationId, month);
  }

  /** 调用流水分页 */
  @Get('records')
  @RequirePermissions('usage:list')
  records(
    @CurrentOrg() org: OrgContext,
    @Query('page') page = '1',
    @Query('pageSize') pageSize = '20',
    @Query('model') model?: string,
    @Query('month') month?: string,
  ) {
    return this.usage.records(
      org.organizationId,
      Number(page),
      Number(pageSize),
      model,
      month,
    );
  }
}
