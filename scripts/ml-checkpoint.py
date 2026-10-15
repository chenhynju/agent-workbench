"""Read current local acceptance summaries without credentials or model bytes."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
logs = ['ml-team-execution-20261015.log', 'ml-final-lint-20261015.log', 'ml-final-nest-tests-20261015.log',
        'ml-reportwriter-historical-20261015.log', 'ml-real-recovery-fixed-20261015.log',
        'ml-control-final-20261015.log', 'ml-postgres-final-20261015.log']
for name in logs:
    path = ROOT / '.test-runs' / name
    print(json.dumps({'log': name, 'tail': path.read_text(encoding='utf-8', errors='replace').splitlines()[-5:] if path.exists() else ['NOT_CREATED']}, ensure_ascii=True))
