import { Injectable } from '@nestjs/common';
import { Prisma } from '@prisma/client';
import type { TxClient } from '../../prisma/prisma.service';
import type { OrgContext } from '../decorators/current-org.decorator';

/**
 * 数据权限：裁剪部门体系后仅保留两种范围。
 *  - ALL：组织内全部成员
 *  - SELF：仅本人（fail-closed 默认值）
 * 多角色取并集：任一角色为 ALL 即全部可见。
 */
@Injectable()
export class DataScopeService {
  async buildMembershipWhere(
    _tx: TxClient,
    orgContext: OrgContext,
    currentUserId: string,
  ): Promise<Prisma.MembershipWhereInput> {
    if (orgContext.dataScopes.includes('ALL')) {
      return {};
    }
    return { userId: currentUserId };
  }
}
