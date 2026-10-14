import {
  Controller, Get, Post, Patch, Body, Param, UseGuards, Req,
} from '@nestjs/common';
import { Request } from 'express';
import { PrismaService } from '../../prisma/prisma.service';
import { OrgContextGuard } from '../../common/guards/org-context.guard';
import { PermissionsGuard } from '../../common/guards/permissions.guard';
import { RequirePermissions } from '../../common/decorators/permissions.decorator';
import { CurrentOrg, OrgContext } from '../../common/decorators/current-org.decorator';
import { CurrentUser } from '../../common/decorators/current-user.decorator';
import { AuditService, BusinessType } from '../audit/audit.service';
import { ApiKeysService } from './apikeys.service';
import { CreateApiKeyDto, UpdateApiKeyDto } from './dto/api-key.dto';

@Controller('api-keys')
@UseGuards(OrgContextGuard, PermissionsGuard)
export class ApiKeysController {
  constructor(
    private readonly prisma: PrismaService,
    private readonly apiKeys: ApiKeysService,
    private readonly audit: AuditService,
  ) {}

  /** Key 列表（绝不下发哈希；前端只能看到前缀） */
  @Get()
  @RequirePermissions('apikey:list')
  list(@CurrentOrg() org: OrgContext) {
    return this.apiKeys.list(org.organizationId);
  }

  /** 创建 Key：明文仅此一次返回，落库的只有 sha256 哈希 */
  @Post()
  @RequirePermissions('apikey:manage')
  async create(
    @Body() dto: CreateApiKeyDto,
    @CurrentOrg() org: OrgContext,
    @CurrentUser() me: { id: string },
    @Req() req: Request,
  ) {
    return this.prisma.withOrg(org.organizationId, async (tx) => {
      const result = await this.apiKeys.create(
        org.organizationId, me.id, dto.name, dto.expiresAt, tx,
      );

      await this.audit.record(tx, {
        organizationId: org.organizationId,
        actorId: me.id,
        title: 'API Key 管理',
        businessType: BusinessType.INSERT,
        action: 'apikey:manage',
        resourceType: 'ApiKey',
        resourceId: result.id,
        after: { name: dto.name },
        traceId: req.traceId,
        ip: req.ip,
        requestMethod: 'POST',
      });

      return result;
    });
  }

  @Patch(':id')
  @RequirePermissions('apikey:manage')
  async rename(
    @Param('id') id: string,
    @Body() dto: UpdateApiKeyDto,
    @CurrentOrg() org: OrgContext,
    @CurrentUser() me: { id: string },
    @Req() req: Request,
  ) {
    return this.prisma.withOrg(org.organizationId, async (tx) => {
      const updated = await this.apiKeys.rename(org.organizationId, id, dto.name, tx);
      await this.audit.record(tx, {
        organizationId: org.organizationId,
        actorId: me.id,
        title: 'API Key 管理',
        businessType: BusinessType.UPDATE,
        action: 'apikey:manage',
        resourceType: 'ApiKey',
        resourceId: id,
        after: { name: dto.name },
        traceId: req.traceId,
        ip: req.ip,
        requestMethod: 'PATCH',
      });
      return updated;
    });
  }

  /** 吊销：立即失效，不可恢复 */
  @Post(':id/revoke')
  @RequirePermissions('apikey:manage')
  async revoke(
    @Param('id') id: string,
    @CurrentOrg() org: OrgContext,
    @CurrentUser() me: { id: string },
    @Req() req: Request,
  ) {
    return this.prisma.withOrg(org.organizationId, async (tx) => {
      const revoked = await this.apiKeys.revoke(org.organizationId, id, tx);
      await this.audit.record(tx, {
        organizationId: org.organizationId,
        actorId: me.id,
        title: 'API Key 管理',
        businessType: BusinessType.STATUS,
        action: 'apikey:manage',
        resourceType: 'ApiKey',
        resourceId: id,
        after: { status: 'REVOKED' },
        traceId: req.traceId,
        ip: req.ip,
        requestMethod: 'POST',
      });
      return revoked;
    });
  }
}
