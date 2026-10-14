/** Add a permission/menu only. Never seeds, truncates, or grants ordinary users new rights. */
import 'dotenv/config';
import { PrismaClient } from '@prisma/client';
import { MENUS } from '../prisma/catalog';

async function main() {
  if (!process.env.DATABASE_ADMIN_URL) throw new Error('Explicit administrator connection required');
  const db = new PrismaClient({ datasources: { db: { url: process.env.DATABASE_ADMIN_URL } } });
  try {
    const menus = MENUS.filter(m => ['menu_datasets', 'btn_datasets_manage'].includes(m.id));
    await db.$transaction(async tx => {
      if (!await tx.menu.findUnique({ where: { id: 'dir_ai' } })) throw new Error('Existing AI menu required');
      for (const menu of menus) await tx.menu.upsert({ where: { id: menu.id }, create: menu, update: menu });
      // Owners already possess all permissions; other roles must be explicitly assigned by an owner.
      const owners = await tx.role.findMany({ where: { key: 'OWNER', status: 'NORMAL' }, select: { id: true } });
      await tx.roleMenu.createMany({ data: owners.flatMap(role => menus.map(menu => ({ roleId: role.id, menuId: menu.id }))), skipDuplicates: true });
    });
    console.log('Dataset permissions registered; ordinary-role permissions preserved. Assign datasets:read/manage explicitly.');
  } finally { await db.$disconnect(); }
}
main().catch(error => { console.error(error.message); process.exitCode = 1; });
