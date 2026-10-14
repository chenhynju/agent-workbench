"""Archive an explicit source allowlist without credentials or runtime data."""
import hashlib
import json
import os
import tarfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIRS = ('app', 'console', 'docs', 'scripts', 'tests', 'deploy', 'templates', '.github')
SKIP = {'node_modules', '.next', 'dist', '.git', '.vercel', '__pycache__', '.pgdata-llm', 'coverage', '.pytest_cache', '.turbo'}

def allowed(path):
    name = path.name.lower()
    return (not any(p in SKIP or p.startswith('.pgdata') for p in path.relative_to(ROOT).parts)
            and not (name.startswith('.env') and not name.endswith('.example'))
            and not name.endswith(('.local.txt', '.local.json', '.log', '.pyc', '.db', '.sqlite', '.sqlite3'))
            and not ('credentials' in name and name.endswith('.json'))
            and not path.is_symlink())

def main():
    files = []
    for directory in DIRS:
        for current, subdirs, names in os.walk(ROOT / directory, followlinks=False):
            subdirs[:] = [d for d in subdirs if d not in SKIP and not d.startswith('.pgdata') and not (Path(current) / d).is_symlink()]
            for name in names:
                path = Path(current) / name
                if path.is_file() and allowed(path):
                    files.append(path)
    for path in ROOT.iterdir():
        if path.is_file() and allowed(path) and (path.name in {'.gitignore', '.dockerignore', 'README.md', 'pyproject.toml', 'start.ps1', 'Dockerfile', 'Dockerfile.console', 'Caddyfile.backend'} or path.name.startswith(('requirements', 'compose.')) or path.name in {'.env.example', '.env.production.example'}):
            files.append(path)
    files = sorted(set(files))
    stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
    target = ROOT / 'data' / 'source-archives' / stamp
    target.mkdir(parents=True, exist_ok=False)
    entries = [{'path': p.relative_to(ROOT).as_posix(), 'bytes': p.stat().st_size, 'sha256': hashlib.sha256(p.read_bytes()).hexdigest()} for p in files]
    (target / 'manifest.json').write_text(json.dumps(entries, ensure_ascii=False, indent=2), encoding='utf-8')
    (target / 'git-paths.nul').write_bytes(b'\0'.join(e['path'].encode() for e in entries) + b'\0')
    archive = target / 'source.tgz'
    with tarfile.open(archive, 'w:gz') as tar:
        for path in files:
            tar.add(path, arcname=path.relative_to(ROOT).as_posix(), recursive=False)
    with tarfile.open(archive) as tar:
        assert sorted(tar.getnames()) == sorted(e['path'] for e in entries)
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    (target / 'source.sha256').write_text(digest + '  source.tgz\n', encoding='ascii')
    print(json.dumps({'directory': str(target), 'files': len(files), 'bytes': archive.stat().st_size, 'sha256': digest}))

if __name__ == '__main__':
    main()
