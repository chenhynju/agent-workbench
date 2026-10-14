import 'dotenv/config';
import { PrismaClient } from '@prisma/client';

/** Add only the configured runtime model; never seed users or demo data. */
async function main() {
  const endpoint = new URL(process.env.MODEL_URL || '');
  const allowed = (process.env.MODEL_ALLOWED_HOSTS || '').split(',').map(v => v.trim());
  if (endpoint.protocol !== 'https:' || !allowed.includes(endpoint.hostname) ||
      endpoint.username || endpoint.password || endpoint.search || endpoint.hash ||
      !endpoint.pathname.endsWith('/chat/completions')) throw Error('Invalid configured model endpoint');
  const slug = process.env.MODEL_NAME?.trim();
  if (!slug) throw Error('MODEL_NAME is required');
  const price = (key: string) => {
    const value = process.env[key]?.trim();
    if (!value || !Number.isFinite(Number(value)) || Number(value) < 0) throw Error(`${key} is required`);
    return value;
  };
  const positive = (key: string, fallback: number) => {
    const value = Number(process.env[key] || fallback);
    if (!Number.isSafeInteger(value) || value <= 0) throw Error(`Invalid ${key}`);
    return value;
  };
  const model = { slug, name: slug, contextWindow: positive('MODEL_CONTEXT_WINDOW', 32768),
    maxOutputTokens: positive('MODEL_MAX_OUTPUT_TOKENS', 4096),
    pricePerMTokIn: price('MODEL_INPUT_USD_PER_MILLION'),
    pricePerMTokOut: price('MODEL_OUTPUT_USD_PER_MILLION'), status: 'NORMAL' as const, sort: 0 };
  if (model.maxOutputTokens >= model.contextWindow) throw Error('Output limit must be below context window');
  const prisma = new PrismaClient({ datasources: { db: { url: process.env.DATABASE_ADMIN_URL } } });
  try {
    await prisma.$transaction(async tx => {
      const providerData = { name: '团队默认', baseUrl: endpoint.href.replace(/\/chat\/completions$/, ''),
        envKey: 'MODEL_KEY', status: 'NORMAL' as const, sort: 0 };
      const provider = await tx.aiProvider.upsert({ where: { slug: 'runtime-default' },
        create: { slug: 'runtime-default', ...providerData }, update: providerData });
      const existing = await tx.aiModel.findUnique({ where: { slug } });
      if (existing && existing.providerId !== provider.id) throw Error('Model slug belongs to another provider; explicit migration required');
      await tx.aiModel.upsert({ where: { slug }, create: { ...model, providerId: provider.id }, update: model });
    });
    console.log('Configured runtime model synchronized to Playground; no credentials or users changed.');
  } finally { await prisma.$disconnect(); }
}
main().catch(() => { console.error('Playground model sync failed; check endpoint, price and catalog configuration.'); process.exitCode = 1; });
