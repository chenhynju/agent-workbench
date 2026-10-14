import 'dotenv/config';
import { PrismaClient } from '@prisma/client';
import { spawnSync } from 'node:child_process';
import { enableRls } from './enable-rls';

async function main() {
  const url = process.env.DATABASE_ADMIN_URL;
  if (!url || new URL(url).hostname !== '127.0.0.1' || new URL(url).port !== '55435') {
    throw new Error('Demo initialization is restricted to the new local Agent database on port 55435.');
  }
  const prisma = new PrismaClient({ datasources: { db: { url } } });
  try {
    const menus = await prisma.menu.count();
    console.log(`Local database initialization check: ${menus} menus, ${await prisma.user.count()} users, ${await prisma.organization.count()} organizations.`);
    if (await prisma.menu.findUnique({ where: { id: 'menu_agents' } })) {
      console.log('Existing Agent demo database preserved.');
      await enableRls(prisma);
      return;
    }
    if (await prisma.user.count() > 0 || await prisma.organization.count() > 0) {
      throw new Error('Database contains users or organizations; refusing destructive seed.');
    }
    const result = spawnSync(process.execPath, [require.resolve('ts-node/dist/bin.js'), 'prisma/seed.ts'],
      { stdio: 'inherit', env: process.env });
    if (result.status !== 0) throw new Error('Seed failed');
    await enableRls(prisma);
    console.log('Agent database seeded; FORCE RLS enabled.');
  } finally { await prisma.$disconnect(); }
}
main().catch(error => { console.error(error.message); process.exitCode = 1; });
