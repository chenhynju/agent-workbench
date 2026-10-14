import { Injectable } from '@nestjs/common';
import type { TxClient } from '../../prisma/prisma.service';

/**
 * 组织开通：注册 / OAuth 首登 / 手动建组织时，把系统模板角色克隆为组织角色。
 * 所有方法都在调用方事务内执行（注册用 prisma.provision，seed 用独立事务）。
 */
@Injectable()
export class ProvisioningService {
  /**
   * 将 organization_id IS NULL 的模板角色克隆为指定组织的角色（含 RoleMenu）。
   * 返回 模板 key -> 组织角色 id 的映射。
   */
  async cloneTemplateRoles(tx: TxClient, organizationId: string): Promise<Map<string, string>> {
    const templates = await tx.role.findMany({
      where: { organizationId: null },
      include: { menus: true },
      orderBy: { sort: 'asc' },
    });

    const keyToId = new Map<string, string>();
    for (const t of templates) {
      const created = await tx.role.create({
        data: {
          organizationId,
          name: t.name,
          key: t.key,
          sort: t.sort,
          dataScope: t.dataScope,
          status: t.status,
          remark: t.remark,
        },
      });
      keyToId.set(t.key, created.id);

      if (t.menus.length > 0) {
        await tx.roleMenu.createMany({
          data: t.menus.map((rm) => ({ roleId: created.id, menuId: rm.menuId })),
          skipDuplicates: true,
        });
      }
    }
    return keyToId;
  }
}
