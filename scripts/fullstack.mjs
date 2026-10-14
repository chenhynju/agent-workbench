import { createRequire } from 'node:module';
import { dirname, isAbsolute, join, relative, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { randomBytes } from 'node:crypto';
import { spawn } from 'node:child_process';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const consoleRoot = join(root, 'console');
const apiRoot = join(consoleRoot, 'apps', 'api');
const webServeRoot = resolve(process.env.WORKBENCH_TEST_WEB_DIR || join(consoleRoot, 'apps', 'web'));
if (process.env.WORKBENCH_TEST_WEB_DIR) {
  const within = relative(join(root, '.test-runs'), webServeRoot);
  if (isAbsolute(within) || within.startsWith('..') || !existsSync(join(webServeRoot, '.next', 'BUILD_ID'))) {
    throw new Error('Test Web must be an already-built workspace .test-runs directory');
  }
}
const requireApi = createRequire(join(apiRoot, 'package.json'));
const requireWeb = createRequire(join(consoleRoot, 'apps', 'web', 'package.json'));
const children = [];
let pg;
let pgControl;
let pgStarted = false;
let stopping = false;

async function stop(code = 0) {
  if (stopping) return;
  stopping = true;
  for (const child of children.reverse()) if (child.exitCode === null) child.kill();
  if (pgStarted && pgControl) await control(['-D', join(root, 'data', 'postgres'), '-m', 'fast', '-w', '-t', '30', 'stop'])
    .catch(error => console.error('Database stop:', error.message));
  process.exit(code);
}
process.on('SIGINT', () => void stop());
process.on('SIGTERM', () => void stop());
process.stdin.setEncoding('utf8');
process.stdin.on('data', value => { if (value.trim() === 'stop') void stop(); });

function control(args) {
  return new Promise((resolvePromise, reject) => {
    const child = spawn(pgControl, args, { windowsHide: true, stdio: 'inherit' });
    child.on('error', reject);
    child.on('exit', code => code === 0 ? resolvePromise() : reject(new Error(`PostgreSQL control failed (${code})`)));
  });
}

async function run(command, environment = {}) {
  // Run only the existing package scripts using already installed CLIs. Package-manager
  // auto-install checks can otherwise delay startup or mutate shared dependencies.
  const name = command.split(/\s+/).at(-1);
  const scripts = JSON.parse(readFileSync(join(consoleRoot, 'package.json'), 'utf8')).scripts;
  const known = {
    'db:generate': ['prisma', 'generate'], 'db:deploy': ['prisma', 'migrate', 'deploy'],
    'db:role': ['ts-node', 'scripts/create-app-role.ts'],
    'db:prepare-agent': ['ts-node', 'scripts/prepare-agent-db.ts'],
    'db:verify': ['ts-node', 'scripts/verify-db.ts'],
  };
  const invoke = (cli, args, cwd) => new Promise((resolvePromise, reject) => {
    const child = spawn(process.execPath, [cli, ...args], { cwd, stdio: 'inherit', windowsHide: true,
      env: { ...process.env, ...environment } });
    child.on('error', reject);
    child.on('exit', code => code === 0 ? resolvePromise() : reject(new Error(`${name} failed (${code})`)));
  });
  if (name === 'build' && scripts.build === 'pnpm -r run build') {
    const apiScript = JSON.parse(readFileSync(join(apiRoot, 'package.json'), 'utf8')).scripts.build;
    const webRoot = join(consoleRoot, 'apps', 'web');
    const webScript = JSON.parse(readFileSync(join(webRoot, 'package.json'), 'utf8')).scripts.build;
    if (apiScript !== 'nest build' || webScript !== 'next build') throw new Error('Build scripts changed; review startup mapping');
    await invoke(requireApi.resolve('@nestjs/cli/bin/nest.js'), ['build'], apiRoot);
    return invoke(requireWeb.resolve('next/dist/bin/next'), ['build'], webRoot);
  }
  const args = known[name];
  if (!args || scripts[name] !== `pnpm --filter @llm-console/api exec ${args.join(' ')}`) {
    throw new Error('Unrecognized or changed startup script');
  }
  const [tool, ...parameters] = args;
  console.log(`Running registered ${name} with installed ${tool}…`);
  return invoke(requireApi.resolve(tool === 'prisma' ? 'prisma/build/index.js' : 'ts-node/dist/bin.js'), parameters, apiRoot);
}
function service(executable, args, cwd, environment = {}) {
  const child = spawn(executable, args, { cwd, env: { ...process.env, ...environment }, stdio: 'inherit', windowsHide: true });
  children.push(child);
  child.on('error', error => { console.error(error.message); void stop(1); });
  child.on('exit', code => { if (!stopping) { console.error(`Service exited (${code})`); void stop(1); } });
  return child;
}
async function wait(url, timeoutMs = 300_000) {
  const deadline = Date.now() + timeoutMs;
  for (let i = 0; Date.now() < deadline; i++) {
    try { if ((await fetch(url, { signal: AbortSignal.timeout(1000) })).ok) return; } catch {}
    await new Promise(r => setTimeout(r, 500));
    if (i > 0 && i % 40 === 0) console.log(`Waiting for ${url}…`);
  }
  throw new Error(`Service did not become ready: ${url}`);
}
async function pythonRun(python, args, environment = {}) {
  await new Promise((resolve, reject) => {
    const child = spawn(python, args, { cwd: root, env: { ...process.env, ...environment }, stdio: 'inherit', windowsHide: true });
    child.on('error', reject); child.on('exit', code => code === 0 ? resolve() : reject(new Error('Python initialization failed')));
  });
}
async function main() {
  const python = join(root, '.venv', 'Scripts', 'python.exe');
  if (!existsSync(python)) throw new Error('Install the Python environment first; see FULLSTACK.md.');
  requireApi('dotenv').config({ path: join(root, '.env') });
  const configPath = join(root, 'data', 'fullstack.config.json');
  mkdirSync(join(root, 'data'), { recursive: true });
  if (!existsSync(configPath)) writeFileSync(configPath, JSON.stringify({ jwt: randomBytes(32).toString('hex'),
    bridge: randomBytes(32).toString('hex') }), { mode: 0o600 });
  const config = JSON.parse(readFileSync(configPath, 'utf8'));
  Object.assign(process.env, {
    DATABASE_ADMIN_URL: 'postgresql://llm:llm_dev_pwd@127.0.0.1:55435/llm?schema=public',
    DATABASE_URL: 'postgresql://llm_app:llm_app_pwd@127.0.0.1:55435/llm?schema=public',
    DATABASE_SHADOW_URL: 'postgresql://llm_app:llm_app_pwd@127.0.0.1:55435/llm_shadow?schema=public',
    JWT_SECRET: config.jwt, APP_PORT: '3101', APP_HOST: '127.0.0.1',
    WEB_URL: 'http://127.0.0.1:3100', APP_URL: 'http://127.0.0.1:3101', REDIS_URL: '',
    AGENT_SERVICE_URL: 'http://127.0.0.1:8080', AGENT_AUTH_MODE: 'bridge',
    AGENT_BRIDGE_SECRET: config.bridge, AGENT_DB: join(root, 'data', 'workbench.db'),
    CONSOLE_API_URL: 'http://127.0.0.1:3101', REQUIRE_EMAIL_VERIFICATION: 'false',
    AGENT_MODE: process.env.AGENT_MODE || 'demo', NODE_ENV: 'development',
  });
  // Never reuse the source project's cluster, credentials, ports, or data directory.
  const { default: EmbeddedPostgres } = await import(pathToFileURL(requireApi.resolve('embedded-postgres')).href);
  const requireEmbedded = createRequire(requireApi.resolve('embedded-postgres'));
  const native = await import(pathToFileURL(requireEmbedded.resolve('@embedded-postgres/windows-x64')).href);
  pgControl = native.pg_ctl;
  pg = new EmbeddedPostgres({ databaseDir: join(root, 'data', 'postgres'), user: 'llm', password: 'llm_dev_pwd',
    port: 55435, persistent: true, postgresFlags: ['-h', '127.0.0.1', '-c', 'listen_addresses=127.0.0.1'],
    onLog: message => console.log('[postgres]', message), onError: message => console.error(message) });
  console.log('Starting isolated local PostgreSQL on :55435…');
  if (!existsSync(join(root, 'data', 'postgres', 'PG_VERSION'))) await pg.initialise();
  // pg_ctl performs graceful start/stop. The library's Windows force-kill can leave IO workers behind.
  pgStarted = true;
  await control(['-D', join(root, 'data', 'postgres'), '-l', join(root, 'data', 'postgres.log'),
    '-o', '-p 55435 -h 127.0.0.1 -c listen_addresses=127.0.0.1', '-w', '-t', '30', 'start']);
  const sql = pg.getPgClient('postgres');
  await sql.connect();
  try {
    if (!(await sql.query("SELECT 1 FROM pg_database WHERE datname='llm'")).rowCount) await sql.query('CREATE DATABASE llm');
  } finally { await sql.end(); }
  const pnpm = process.platform === 'win32' ? 'pnpm.cmd' : 'pnpm';
  await run(`${pnpm} db:generate`);
  await run(`${pnpm} db:deploy`);
  await run(`${pnpm} db:role`);
  await run(`${pnpm} db:prepare-agent`);
  await run(`${pnpm} db:verify`);
  if (!existsSync(join(apiRoot, 'dist', 'main.js')) || !existsSync(join(webServeRoot, '.next', 'BUILD_ID'))) {
    await run(`${pnpm} build`, { NODE_ENV: 'production' });
  }
  if (process.env.AGENT_STORAGE !== 'sqlite') {
    const executionPath = join(root, 'data', 'execution.config.json');
    if (!existsSync(executionPath)) writeFileSync(executionPath, JSON.stringify({ api: randomBytes(24).toString('hex'), worker: randomBytes(24).toString('hex') }), { mode: 0o600 });
    const execution = JSON.parse(readFileSync(executionPath, 'utf8'));
    const database = pg.getPgClient('postgres'); await database.connect();
    try {
      if (!(await database.query("SELECT 1 FROM pg_database WHERE datname='agent_workbench'")).rowCount) await database.query('CREATE DATABASE agent_workbench');
    } finally { await database.end(); }
    const admin = 'postgresql://llm:llm_dev_pwd@127.0.0.1:55435/agent_workbench';
    const apiUrl = `postgresql://agent_api:${execution.api}@127.0.0.1:55435/agent_workbench`;
    const workerUrl = `postgresql://agent_worker:${execution.worker}@127.0.0.1:55435/agent_workbench`;
    await pythonRun(python, ['-m', 'app.migrate'], { AGENT_DATABASE_ADMIN_URL: admin, AGENT_API_DB_PASSWORD: execution.api, AGENT_WORKER_DB_PASSWORD: execution.worker });
    await pythonRun(python, ['-m', 'app.import_sqlite'], { AGENT_DATABASE_URL: workerUrl });
    Object.assign(process.env, { AGENT_DATABASE_URL: apiUrl, AGENT_WORKER_DATABASE_URL: workerUrl, AGENT_CHECKPOINT_URL: workerUrl });
  }
  const workers = Number(process.env.AGENT_WORKERS || '2');
  if (!Number.isInteger(workers) || workers < 1 || workers > 8 || (process.env.AGENT_STORAGE === 'sqlite' && workers !== 1)) throw new Error('Use 1-8 PostgreSQL Workers or exactly one SQLite Worker');
  for (let i = 0; i < workers; i++) service(python, ['-m', 'app.worker'], root);
  service(python, ['-m', 'uvicorn', 'app.api:app', '--host', '127.0.0.1', '--port', '8080'], root);
  await wait('http://127.0.0.1:8080/health');
  console.log('Starting console API on :3101…');
  service(process.execPath, [join(apiRoot, 'dist', 'main.js')], apiRoot);
  await wait('http://127.0.0.1:3101/api/v1/health/live');
  service(process.execPath, [requireWeb.resolve('next/dist/bin/next'), 'start', '-H', '127.0.0.1', '-p', '3100'], webServeRoot, { NODE_ENV: 'production' });
  await wait('http://127.0.0.1:3100/login');
  console.log('Agent Workbench ready: http://127.0.0.1:3100/agents');
  console.log('Demo accounts: member@acme.dev / reviewer@acme.dev; password: 12345678');
  console.log('Ctrl+C stops all services and preserves data.');
}
main().catch(error => { console.error(error?.message ?? String(error)); void stop(1); });
