"""Private PostgreSQL backup; optional restore into a fresh validation database."""
import argparse
import json
import os
import re
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify', action='store_true')
    parser.add_argument('--directory', default='/opt/agent-workbench/shared/backups')
    args = parser.parse_args()
    container = 'agent-workbench-postgres-1'
    os.umask(0o077)
    directory = Path(args.directory).resolve()
    directory.mkdir(parents=True, mode=0o700, exist_ok=True)
    if directory.stat().st_mode & 0o077:
        raise RuntimeError('Backup directory must only be accessible to its owner')

    def run(command, data=None):
        result = subprocess.run(command, input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if result.returncode:
            raise RuntimeError('Database operation failed: ' + result.stderr.decode(errors='replace')[:500])
        return result.stdout

    def sql(database, query):
        return run(['docker', 'exec', container, 'psql', '-U', 'administrator', '-d', database,
                    '-v', 'ON_ERROR_STOP=1', '-At', '-c', query]).decode().strip()

    stamp = datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ') + '_' + uuid4().hex[:8]
    backup = directory / ('workbench-' + stamp + '.dump')
    try:
        with backup.open('xb') as output:
            result = subprocess.run(['docker', 'exec', container, 'pg_dump', '-U', 'administrator',
                                     '-d', 'workbench', '-Fc'], stdout=output, stderr=subprocess.PIPE)
        if result.returncode or backup.stat().st_size == 0:
            raise RuntimeError('Database backup failed')
    except Exception:
        # Only this invocation's incomplete file may be removed.
        if backup.is_file() and not backup.is_symlink():
            backup.unlink()
        raise

    evidence = {'status': 'backup_completed', 'backup_file': str(backup), 'bytes': backup.stat().st_size,
                'created_utc': stamp, 'restore_verified': False}
    if args.verify:
        database = 'agent_restore_check_' + uuid4().hex
        assert re.fullmatch(r'agent_restore_check_[0-9a-f]{32}', database)
        sql('postgres', 'CREATE DATABASE ' + database)
        try:
            run(['docker', 'exec', '-i', container, 'pg_restore', '-U', 'administrator', '-d', database,
                 '--exit-on-error'], backup.read_bytes())
            tables = sql(database, "SELECT table_schema||'.'||table_name FROM information_schema.tables "
                         "WHERE table_type='BASE TABLE' AND table_schema IN ('public','agent_data','agent_checkpoints') ORDER BY 1").splitlines()
            counts = {}
            for table in tables:
                schema, name = table.split('.')
                counts[table] = int(sql(database, 'SELECT count(*) FROM "' + schema.replace('"', '""')
                                        + '"."' + name.replace('"', '""') + '"'))
            forced = int(sql(database, "SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
                             "WHERE n.nspname='agent_data' AND c.relname IN ('runs','events','model_calls','search_calls') "
                             "AND c.relrowsecurity AND c.relforcerowsecurity"))
            assert forced == 4 and 'agent_checkpoints.checkpoints' in counts and 'public.sys_user' in counts
            evidence.update(status='restore_verified', restore_verified=True, row_counts=counts,
                            forced_rls_agent_tables=forced)
        finally:
            # Fresh disposable validation database, never the production database.
            sql('postgres', 'DROP DATABASE ' + database)
    (directory / ('workbench-' + stamp + '.json')).write_text(json.dumps(evidence, indent=2), encoding='utf-8')
    print(json.dumps({'status': evidence['status'], 'bytes': evidence['bytes'],
                      'restore_verified': evidence['restore_verified']}))


if __name__ == '__main__':
    main()
