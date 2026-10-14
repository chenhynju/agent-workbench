import 'dotenv/config';
import { strict as assert } from 'node:assert';
import { PrismaClient } from '@prisma/client';
import { PrismaService } from '../src/prisma/prisma.service';

async function main() {
  const app = new PrismaService();
  const admin = new PrismaClient({ datasources: { db: { url: process.env.DATABASE_ADMIN_URL } } });
  try {
    const roles = await app.$queryRaw<Array<{ rolname: string; rolsuper: boolean; rolbypassrls: boolean }>>`
      SELECT rolname, rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user`;
    assert.equal(roles[0].rolsuper, false, 'Application role must not be a superuser');
    assert.equal(roles[0].rolbypassrls, false, 'Application role must not bypass RLS');
    const tables = await admin.$queryRaw<Array<{ relname: string; relrowsecurity: boolean; relforcerowsecurity: boolean }>>`
      SELECT relname, relrowsecurity, relforcerowsecurity FROM pg_class
      WHERE relnamespace = 'public'::regnamespace
        AND relname IN ('ai_api_key', 'ai_chat_session', 'ai_chat_message', 'ai_usage_record')`;
    assert.equal(tables.length, 4);
    assert.ok(tables.every((table) => table.relrowsecurity && table.relforcerowsecurity));
    const policies = await admin.$queryRaw<Array<{ cmd: string; qual: string }>>`
      SELECT cmd, qual FROM pg_policies WHERE schemaname = 'public'
        AND tablename = 'ai_api_key' AND policyname = 'ai_api_key_hash_lookup'`;
    assert.equal(policies.length, 1);
    assert.equal(policies[0].cmd, 'SELECT');
    assert.ok(policies[0].qual.includes('app.api_key_hash'));
    assert.equal(await app.chatSession.count(), 0, 'Missing organization context must fail closed');
    assert.equal(await app.apiKey.count(), 0);
    assert.equal(await app.usageRecord.count(), 0);
    // A typed query also checks that the migrated columns exist; returns no business data.
    await app.usageRecord.findMany({ take: 1, select: { status: true, reservedTokens: true, usageEstimated: true, completedAt: true } });
    console.log(`Database verified: application role ${roles[0].rolname}, 4 AI tables FORCE RLS, hash lookup SELECT-only, migrated schema.`);
  } finally {
    await app.$disconnect();
    await admin.$disconnect();
  }
}

main().catch((error) => { console.error(error); process.exitCode = 1; });
