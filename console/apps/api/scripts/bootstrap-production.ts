import 'dotenv/config';
import { PrismaClient } from '@prisma/client';
import { MENUS, ROLES } from '../prisma/catalog';
const prisma = new PrismaClient({ datasources: { db: { url: process.env.DATABASE_ADMIN_URL } } });
async function main() {
  await prisma.$transaction(async tx => {
    for (const menu of MENUS) await tx.menu.upsert({ where: { id: menu.id }, create: menu, update: {} });
    for (const template of ROLES) {
      const existing = await tx.role.findFirst({ where: { key: template.key, organizationId: null } });
      const role = existing || await tx.role.create({ data: { key: template.key, name: template.name, sort: template.sort, dataScope: template.dataScope, remark: template.remark } });
      await tx.roleMenu.createMany({ data: template.menuIds.map(menuId => ({ roleId: role.id, menuId })), skipDuplicates: true });
    }
  });
  console.log('Production permission catalog initialized; no users, passwords or demo business data created.');
}
main().catch(error => { console.error(error.message); process.exitCode = 1; }).finally(() => prisma.$disconnect());
