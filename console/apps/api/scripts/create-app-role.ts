/**
 * 创建应用专用最小权限数据库角色 llm_app（NOSUPERUSER / NOBYPASSRLS）。
 * RLS 只对非超级用户且无 BYPASSRLS 的角色真正生效。
 *
 * 运行：npx ts-node --transpile-only scripts/create-app-role.ts
 * 幂等：角色已存在时补齐密码与授权。
 */
import { PrismaClient } from '@prisma/client';
import 'dotenv/config';

const APP_ROLE = 'llm_app';
const APP_PWD = process.env.DB_APP_PASSWORD || 'llm_app_pwd';
if (!/^[A-Za-z0-9_-]+$/.test(APP_PWD) || (process.env.NODE_ENV === 'production' && APP_PWD.length < 24)) throw new Error('Use a generated database password of at least 24 letters/digits in production');

// 建角色必须用管理连接（此时 llm_app 可能尚不存在）
const adminUrl = process.env.DATABASE_ADMIN_URL ?? process.env.DATABASE_URL ?? '';
const prisma = new PrismaClient({
  datasources: { db: { url: adminUrl } },
});

// 表 owner：取管理连接串用户名（嵌入式为 llm，本机安装通常为 postgres）
const TABLE_OWNER = decodeURIComponent(
  adminUrl.replace(/^[a-zA-Z]+:\/\/([^:]+):.*$/, '$1'),
);

async function main() {
  await prisma.$executeRawUnsafe(`DO $$
  BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '${APP_ROLE}') THEN
      CREATE ROLE ${APP_ROLE} LOGIN PASSWORD '${APP_PWD}'
        NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOINHERIT;
    ELSE
      ALTER ROLE ${APP_ROLE} LOGIN PASSWORD '${APP_PWD}'
        NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOINHERIT;
    END IF;
  END $$;`);

  await prisma.$executeRawUnsafe('REVOKE CREATE ON SCHEMA public FROM llm_app');
  await prisma.$executeRawUnsafe('GRANT USAGE ON SCHEMA public TO llm_app');
  await prisma.$executeRawUnsafe('REVOKE TRUNCATE,REFERENCES,TRIGGER ON ALL TABLES IN SCHEMA public FROM llm_app');
  await prisma.$executeRawUnsafe('GRANT SELECT,INSERT,UPDATE,DELETE ON ALL TABLES IN SCHEMA public TO llm_app');
  await prisma.$executeRawUnsafe('GRANT USAGE,SELECT ON ALL SEQUENCES IN SCHEMA public TO llm_app');

  // 未来 migrate 新建表（owner=管理员）时自动授权
  await prisma.$executeRawUnsafe(`
    ALTER DEFAULT PRIVILEGES FOR ROLE ${TABLE_OWNER} IN SCHEMA public
      GRANT SELECT,INSERT,UPDATE,DELETE ON TABLES TO llm_app`);
  await prisma.$executeRawUnsafe(`
    ALTER DEFAULT PRIVILEGES FOR ROLE ${TABLE_OWNER} IN SCHEMA public
      GRANT USAGE,SELECT ON SEQUENCES TO llm_app`);

  const rows: any = await prisma.$queryRaw`
    SELECT rolname, rolsuper, rolbypassrls FROM pg_roles
    WHERE rolname IN ('llm', 'llm_app') ORDER BY rolname`;
  console.log('roles:', rows);
  console.log('llm_app ready (use it in DATABASE_URL; admin scripts use DATABASE_ADMIN_URL).');
}

main()
  .then(() => prisma.$disconnect())
  .catch(async (e) => {
    console.error(e);
    await prisma.$disconnect();
    process.exit(1);
  });
