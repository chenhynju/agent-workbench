async function main() {
  const importEsm = new Function('specifier', 'return import(specifier)') as (specifier: string) => Promise<any>;
  const { pathToFileURL } = await import('node:url');
  const mod: any = await importEsm(pathToFileURL(require.resolve('embedded-postgres')).href);
  const EmbeddedPostgres = mod.EmbeddedPostgres || mod.default;

  const pg = new EmbeddedPostgres({
    databaseDir: process.env.PG_DATA_DIR || './.pgdata-agent',
    user: 'llm',
    password: 'llm_dev_pwd',
    port: Number(process.env.PG_PORT || 55435),
    postgresFlags: ['-h', '127.0.0.1', '-c', 'listen_addresses=127.0.0.1'],
    persistent: true,
  });

  await pg.initialise();
  await pg.start();

  console.log(`Postgres started on 127.0.0.1:${process.env.PG_PORT || 55435} (user: llm, db: llm)`);
  console.log('Press Ctrl+C to stop');

  process.on('SIGINT', async () => {
    await pg.stop();
    process.exit(0);
  });
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
