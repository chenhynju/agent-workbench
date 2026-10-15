/** Fresh local browser fixture stack. No root .env, shared DB, seed or shared .next. */
import { createRequire } from 'node:module';
import { join, resolve } from 'node:path';
import { mkdirSync, createWriteStream, writeFileSync, existsSync } from 'node:fs';
import { randomBytes, randomUUID } from 'node:crypto';
import { spawn } from 'node:child_process';
import { createServer } from 'node:net';
import { pathToFileURL } from 'node:url';

const root = resolve(import.meta.dirname, '..');
const apiRoot = join(root, 'console/apps/api');
const requireApi = createRequire(join(apiRoot, 'package.json'));
const requireWeb = createRequire(join(root, 'console/apps/web/package.json'));
const web = resolve(process.argv[2] || '');
const apiBuild = resolve(process.argv[3] || '');
if (!web.startsWith(join(root, '.test-runs/ml-web-build-')) || !existsSync(join(web, '.next/BUILD_ID'))) throw Error('Verified isolated web build required');
if (!apiBuild.startsWith(join(root, '.test-runs/ml-api-build-')) || !existsSync(join(apiBuild, 'dist/main.js'))) throw Error('Verified isolated API build required');
const workspace = join(root, '.test-runs', 'ml-browser-' + randomUUID());
mkdirSync(workspace, { recursive: true });
process.chdir(workspace);
const inherited = Object.fromEntries(Object.entries(process.env).filter(([k]) => ['PATH', 'SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP', 'COMSPEC', 'PATHEXT'].includes(k.toUpperCase())));
const env = { ...inherited, NODE_ENV: 'development', APP_ENV: 'development', PYTHONPATH: root,
  AGENT_DB: join(workspace, 'execution.db'), WORKBENCH_DIR: join(workspace, 'files'), AGENT_AUTH_MODE: 'bridge', AGENT_MODE: 'demo',
  JWT_SECRET: randomBytes(32).toString('hex'), AGENT_BRIDGE_SECRET: randomBytes(32).toString('hex'),
  APP_HOST: '127.0.0.1', APP_PORT: '3101', WEB_URL: 'http://127.0.0.1:3100', APP_URL: 'http://127.0.0.1:3101',
  AGENT_SERVICE_URL: 'http://127.0.0.1:8080', WORKBENCH_PUBLIC_API_URL: 'http://127.0.0.1:3101', REDIS_URL: '' };
const children = [];
// Explicit opt-in for this Windows host: measured cold AppModule import >8min.
// This changes only disposable fixture readiness, never authentication/timeouts.
const slowLocalImports = process.argv.includes('--slow-local-imports');
let pgControl, databaseDir, started = false, stopping = false;
function run(executable, args, extra = {}, logName) {
  return new Promise((res, rej) => {
    const child = spawn(executable, args, { cwd: workspace, env: { ...env, ...extra }, windowsHide: true,
      stdio: logName ? ['ignore', 'pipe', 'pipe'] : 'inherit' });
    if (logName) { const log = createWriteStream(join(workspace, logName)); child.stdout.pipe(log); child.stderr.pipe(log); }
    child.on('error', rej); child.on('exit', code => code === 0 ? res() : rej(Error('Fixture command failed: ' + code)));
  });
}
function service(executable, args, name, extra = {}) {
  const child = spawn(executable, args, { cwd: name === 'web' ? web : workspace, env: { ...env, ...extra }, windowsHide: true });
  children.push(child);
  writeFileSync(join(workspace, 'service-pids.json'), JSON.stringify(children.map(c => c.pid)));
  const log = createWriteStream(join(workspace, name + '.log'));
  child.stdout.pipe(log); child.stderr.pipe(log);
  child.on('error', error => { console.error(error.message); void stop(1); });
  child.on('exit', code => { if (!stopping) { console.error(name + ' exited: ' + code); void stop(1); } });
}
async function stop(code = 0) {
  if (stopping) return;
  stopping = true;
  for (const child of children.reverse()) if (child.exitCode === null) {
    await run('taskkill', ['/PID', String(child.pid), '/T', '/F']).catch(() => {});
  }
  if (started) {
    try {
      await run(pgControl, ['-D', databaseDir, '-m', 'fast', '-w', '-t', '30', 'stop']);
    } catch (error) {
      if (existsSync(join(databaseDir, 'postmaster.pid'))) {
        console.error('Disposable fixture fast stop timed out; stopping only its recorded cluster.');
        await run(pgControl, ['-D', databaseDir, '-m', 'immediate', '-w', '-t', '30', 'stop']).catch(console.error);
      }
    }
  }
  process.exit(code);
}
process.on('SIGINT', () => void stop()); process.on('SIGTERM', () => void stop());
// Browser tooling can hang: bound the fixture stack's lifetime independently.
setTimeout(() => { console.error('Local browser fixture lifetime expired'); void stop(); }, (slowLocalImports ? 45 : 30) * 60 * 1000).unref();
process.stdin.setEncoding('utf8'); process.stdin.on('data', value => { if (value.trim() === 'stop') void stop(); });
async function portAvailable(port) {
  const server = createServer();
  await new Promise((res, rej) => { server.once('error', rej); server.listen(port, '127.0.0.1', res); });
  const assigned = server.address().port;
  await new Promise(res => server.close(res));
  return assigned;
}
async function ready(url, timeoutMs = 300_000) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    try { if ((await fetch(url, { signal: AbortSignal.timeout(1000) })).ok) return; } catch {}
    await new Promise(res => setTimeout(res, 500));
  }
  throw Error('Local fixture did not become ready: ' + url);
}
async function main() {
  for (const port of [3100, 3101]) await portAvailable(port);
  const executionPort = await portAvailable(0);
  env.AGENT_SERVICE_URL = `http://127.0.0.1:${executionPort}`;
  const port = await portAvailable(0);
  const password = randomBytes(24).toString('hex');
  const appPassword = randomBytes(24).toString('hex');
  databaseDir = join(workspace, 'postgres');
  const { default: EmbeddedPostgres } = await import(pathToFileURL(requireApi.resolve('embedded-postgres')).href);
  const requireEmbedded = createRequire(requireApi.resolve('embedded-postgres'));
  const native = await import(pathToFileURL(requireEmbedded.resolve('@embedded-postgres/windows-x64')).href);
  pgControl = native.pg_ctl;
  const pg = new EmbeddedPostgres({ databaseDir, user: 'ml_test_admin', password, port, persistent: true, onLog: () => {}, onError: () => {} });
  await pg.initialise();
  await run(pgControl, ['-D', databaseDir, '-l', join(workspace, 'postgres.log'), '-o', `-p ${port} -h 127.0.0.1`, '-w', '-t', '30', 'start']);
  started = true;
  const sql = pg.getPgClient('postgres'); await sql.connect();
  try { await sql.query('CREATE DATABASE ml_browser_test'); } finally { await sql.end(); }
  const admin = `postgresql://ml_test_admin:${password}@127.0.0.1:${port}/ml_browser_test`;
  Object.assign(env, { DATABASE_ADMIN_URL: admin, DATABASE_URL: admin, DATABASE_SHADOW_URL: admin, DB_APP_PASSWORD: appPassword });
  await run(process.execPath, [requireApi.resolve('prisma/build/index.js'), 'migrate', 'deploy', '--schema', join(apiBuild, 'prisma/schema.prisma')], {}, 'migrations.log');
  const { PrismaClient } = requireApi('@prisma/client');
  const bcrypt = requireApi('bcryptjs');
  requireApi('ts-node').register({ transpileOnly: true, project: join(apiRoot, 'tsconfig.json') });
  const { MENUS } = requireApi(join(apiBuild, 'prisma/catalog.ts'));
  const { enableRls } = requireApi(join(apiBuild, 'scripts/enable-rls.ts'));
  const prisma = new PrismaClient({ datasources: { db: { url: admin } } });
  try {
    if (await prisma.user.count() || await prisma.organization.count()) throw Error('Expected empty isolated fixture DB');
    // Incremental migrations already register some menu IDs. Preserve them.
    await prisma.menu.createMany({ data: MENUS, skipDuplicates: true });
    const owner = await prisma.user.create({ data: { email: 'owner@ml-browser.test', name: 'ML本地验收', passwordHash: await bcrypt.hash('MLlocal-2026-Only!', 10), emailVerifiedAt: new Date() } });
    const guest = await prisma.user.create({ data: { email: 'guest@ml-browser.test', name: '无数据权限验收', passwordHash: await bcrypt.hash('MLlocal-2026-Only!', 10), emailVerifiedAt: new Date() } });
    const organizations = [];
    for (const suffix of ['a', 'b']) {
      const org = await prisma.organization.create({ data: { name: 'ML验收组织' + suffix.toUpperCase(), slug: 'ml-browser-' + suffix } });
      const role = await prisma.role.create({ data: { organizationId: org.id, key: 'OWNER', name: 'Owner', dataScope: 'ALL', menus: { create: MENUS.map(m => ({ menuId: m.id })) } } });
      await prisma.membership.create({ data: { userId: owner.id, organizationId: org.id, roles: { create: { roleId: role.id } } } });
      if (suffix === 'a') {
        const limited = await prisma.role.create({ data: { organizationId: org.id, key: 'GUEST', name: 'Guest', dataScope: 'SELF', menus: { create: [{ menuId: 'menu_dashboard' }] } } });
        await prisma.membership.create({ data: { userId: guest.id, organizationId: org.id, roles: { create: { roleId: limited.id } } } });
      }
      organizations.push({ id: org.id, name: org.name });
    }
    await enableRls(prisma);
    writeFileSync(join(workspace, 'fixtures.json'), JSON.stringify({ owner: owner.id, guest: guest.id, organizations }, null, 2));
  } finally { await prisma.$disconnect(); }
  await run(process.execPath, [requireApi.resolve('ts-node/dist/bin.js'), '--transpile-only', '--project', join(apiRoot, 'tsconfig.json'), join(apiRoot, 'scripts/create-app-role.ts')], {}, 'role.log');
  env.DATABASE_URL = `postgresql://llm_app:${appPassword}@127.0.0.1:${port}/ml_browser_test`;
  const python = join(root, '.venv/Scripts/python.exe');
  if (process.argv.includes('--with-lifecycle-fixture')) {
    await run(python, [join(root, 'scripts/prepare-ml-browser-lifecycle.py'), workspace], {}, 'lifecycle-fixture.log');
  }
  service(python, ['-m', 'app.worker'], 'worker');
  service(python, ['-m', 'uvicorn', 'app.api:app', '--host', '127.0.0.1', '--port', String(executionPort)], 'execution');
  await ready(`http://127.0.0.1:${executionPort}/health`);
  console.log('ML_BROWSER_PHASE execution_ready');
  // Fixture-only diagnostics expose error codes, never credentials, SQL, or body.
  // Preserve the real exception filter and all authentication behavior.
  const diagnosticPath = join(workspace, 'api-diagnostic.cjs');
  writeFileSync(diagnosticPath, `const {HttpExceptionFilter}=require(${JSON.stringify(join(apiBuild, 'dist/common/filters/http-exception.filter.js'))});
const original=HttpExceptionFilter.prototype.catch;
HttpExceptionFilter.prototype.catch=function(error,host){console.error(JSON.stringify({event:'local_fixture_error',name:error?.constructor?.name,code:error?.code,sqlstate:error?.meta?.code,model:error?.meta?.modelName,column:error?.meta?.column}));return original.call(this,error,host);};
require(${JSON.stringify(join(apiBuild, 'dist/main.js'))});\n`);
  service(process.execPath, [diagnosticPath], 'api');
  await ready('http://127.0.0.1:3101/api/v1/health/live', slowLocalImports ? 900_000 : 300_000);
  console.log('ML_BROWSER_PHASE api_ready');
  service(process.execPath, [requireWeb.resolve('next/dist/bin/next'), 'start', '-H', '127.0.0.1', '-p', '3100'], 'web', { NODE_ENV: 'production' });
  await ready('http://127.0.0.1:3100/login');
  console.log('ML_BROWSER_READY ' + workspace);
  console.log('Fresh fixtures only; type stop to shut down this stack.');
}
main().catch(error => { console.error(error.message); console.error('Evidence: ' + workspace); void stop(1); });
