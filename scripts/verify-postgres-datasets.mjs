/** Disposable localhost PG acceptance. Does not read project/production credentials. */
import { createRequire } from 'node:module';
import { resolve, join } from 'node:path';
import { pathToFileURL } from 'node:url';
import { randomBytes, randomUUID } from 'node:crypto';
import { spawn } from 'node:child_process';
import { createServer } from 'node:net';
import { existsSync } from 'node:fs';

const root = resolve(import.meta.dirname, '..');
const requireApi = createRequire(join(root, 'console/apps/api/package.json'));
const { default: EmbeddedPostgres } = await import(pathToFileURL(requireApi.resolve('embedded-postgres')).href);
const requireEmbedded = createRequire(requireApi.resolve('embedded-postgres'));
const native = await import(pathToFileURL(requireEmbedded.resolve('@embedded-postgres/windows-x64')).href);
const server = createServer();
await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
const port = server.address().port;
await new Promise(resolve => server.close(resolve));
const password = randomBytes(24).toString('hex');
const roleApi = randomBytes(24).toString('hex');
const roleWorker = randomBytes(24).toString('hex');
const directory = join(root, 'data', 'dataset-validation-' + randomUUID());
const pg = new EmbeddedPostgres({ databaseDir: directory, user: 'validation_admin', password, port,
  persistent: true, postgresFlags: ['-h', '127.0.0.1'], onLog: () => {}, onError: () => {} });
const control = native.pg_ctl;
function run(executable, args, env = {}) {
  return new Promise((resolve, reject) => {
    const child = spawn(executable, args, { cwd: root, windowsHide: true, env: { ...process.env, ...env }, stdio: 'inherit' });
    child.on('error', reject);
    child.on('exit', code => code === 0 ? resolve() : reject(new Error(`Validation command failed (${code})`)));
  });
}
let started = false;
try {
  await pg.initialise();
  await run(control, ['-D', directory, '-l', join(directory, 'validation.log'), '-o', `-p ${port} -h 127.0.0.1`, '-w', '-t', '30', 'start']);
  started = true;
  const sql = pg.getPgClient('postgres');
  await sql.connect();
  try { await sql.query('CREATE DATABASE dataset_validation_test'); } finally { await sql.end(); }
  const base = `postgresql://validation_admin:${password}@127.0.0.1:${port}/dataset_validation_test`;
  const api = `postgresql://agent_api:${roleApi}@127.0.0.1:${port}/dataset_validation_test`;
  const worker = `postgresql://agent_worker:${roleWorker}@127.0.0.1:${port}/dataset_validation_test`;
  const python = join(root, '.venv/Scripts/python.exe');
  await run(python, ['-m', 'app.migrate'], { AGENT_DATABASE_ADMIN_URL: base, AGENT_API_DB_PASSWORD: roleApi, AGENT_WORKER_DB_PASSWORD: roleWorker });
  const tests = process.argv.includes('--ml-only') ? ['tests/test_governance_postgres.py']
    : process.argv.includes('--lifecycle-only') ? ['tests/test_retention_lifecycle.py', '-k', 'test_postgres_lifecycle']
    : process.argv.includes('--retention-only') ? ['tests/test_retention_scheduler.py', '-k', 'test_postgres_scheduler']
    : process.argv.includes('--data-only') ? ['tests/test_data_postgres.py']
    : ['tests/test_data_postgres.py', 'tests/test_governance_postgres.py', 'tests/test_retention_scheduler.py', 'tests/test_retention_lifecycle.py'];
  await run(python, ['-m', 'pytest', ...tests, '-q', '--tb=short', '--basetemp', join(directory, 'pytest')], {
    APP_ENV: 'development', PG_TEST_API_URL: api, PG_TEST_WORKER_URL: worker, AGENT_DATABASE_URL: api,
  });
  console.log('Isolated PostgreSQL dataset/RLS assertions passed; stopping disposable cluster.');
} finally {
  if (started) {
    try { await run(control, ['-D', directory, '-m', 'fast', '-w', '-t', '30', 'stop']); }
    catch {
      console.log('Fast shutdown timed out; stopping only this disposable test cluster immediately.');
      if (existsSync(join(directory, 'postmaster.pid'))) {
        try { await run(control, ['-D', directory, '-m', 'immediate', '-w', '-t', '30', 'stop']); }
        catch (error) { if (existsSync(join(directory, 'postmaster.pid'))) throw error; }
      }
    }
    console.log('Disposable PostgreSQL cluster stopped; no production changes.');
  }
}
