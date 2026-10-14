"""Synthetic browser fixture only: never an upload, seed, or production migration."""
import json
import os
import sys
import time
from pathlib import Path


def main():
    root = Path(__file__).resolve().parents[1]
    workspace = Path(sys.argv[1]).resolve()
    if workspace.parent != root / '.test-runs' or not workspace.name.startswith('ml-browser-'):
        raise ValueError('isolated_browser_fixture_required')
    sys.path.insert(0, str(root))
    fixtures = json.loads((workspace / 'fixtures.json').read_text())
    os.environ.pop('AGENT_DATABASE_URL', None)
    os.environ.pop('AGENT_WORKER_DATABASE_URL', None)
    os.environ.update(AGENT_DB=str(workspace / 'execution.db'), WORKBENCH_DIR=str(workspace / 'files'), APP_ENV='development')
    
    from app.security import Principal
    from app.store import connection, init
    from app.workbench.data.datasets import snapshot_metadata, version_detail, visible_version
    from app.workbench.data.governance import Dictionary, backfill_verified, publish_dictionary
    from app.workbench.data.retention import cleanup_retired, retire_expired
    from tests.test_dataset_versions import publish_fixture
    
    init()
    principal = Principal(fixtures['organizations'][0]['id'], fixtures['owner'])
    evidence = workspace / 'lifecycle-fixture.json'
    if len(sys.argv) > 2 and sys.argv[2] == '--retire':
        saved = json.loads(evidence.read_text())
        retire_expired(principal, saved['version_id'], saved['governance_hash'], now=saved['expires_at'] + 1)
        result = cleanup_retired(principal, saved['version_id'])
        saved['retirement'] = result
        evidence.write_text(json.dumps(saved, indent=2), encoding='utf-8')
        print(json.dumps({'synthetic_retired': saved['version_id'], 'status': result['status']}))
    else:
        files = workspace / 'files'
        version, _, _ = publish_fixture(files, tenant=principal.tenant, owner=principal.actor)
        with connection(principal) as db:
            row = visible_version(db, version, principal)
            metadata = snapshot_metadata(db, row)
        detail = version_detail(row, metadata)
        with connection(principal) as db:
            backfill_verified(db, row, detail, principal)
            dictionary = Dictionary.model_validate({'columns': [{'name': c['name'], 'logical_dtype': c['logical_dtype'], 'privacy': 'internal'}
                                                    for c in detail['schema']['columns']], 'allowed_purposes': ['view'], 'expires_at': time.time() + 3600})
            policy = publish_dictionary(db, version, principal, dictionary, 0)
            db.execute('UPDATE runs SET input=? WHERE id=?', (json.dumps({'kind': 'analysis', 'goal': 'synthetic browser lifecycle acceptance', 'assets': []}), row['run_id']))
        evidence.write_text(json.dumps({'version_id': version, 'run_id': row['run_id'], 'expires_at': dictionary.expires_at,
                                       'governance_hash': policy['governance_hash'], 'level': 'synthetic_browser_fixture_not_cleaning_acceptance'}, indent=2), encoding='utf-8')
        print(json.dumps({'synthetic_version': version, 'run_id': row['run_id']}))
    

if __name__ == '__main__':
    main()
