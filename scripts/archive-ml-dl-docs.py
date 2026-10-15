"""Archive this ML/DL discussion's docs and synthetic inputs from explicit lists."""
import hashlib
import json
import subprocess
import zipfile
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
LAB = Path('outputs/ml-business-lab-20261015')


def main():
    documents = ['ML_DL_PRODUCT_AND_TRIAL_ARCHIVE', 'ML_DL_DEVELOPMENT_CHECKLIST',
                 'ML_REMAINING_20261015', 'CONTROLLED_ML_DESIGN', 'PYTORCH_EXECUTION_DESIGN',
                 'DATA_AI_PLATFORM_REQUIREMENTS', 'DATA_AI_PLATFORM_DESIGN',
                 'DATA_AI_PLATFORM_TEST_PLAN', 'DATA_AI_PLATFORM_USER_GUIDE',
                 'ML_IMPLEMENTATION_HANDOFF', 'ML_OPERATION_MANUAL']
    paths = [Path('docs') / (name + '.zh-CN.md') for name in documents]
    paths += [Path('README.md'), Path('.gitignore'),
              Path('scripts/build-ml-business-lab.py'), Path('scripts/verify-ml-business-lab.py'),
              Path('scripts/archive-ml-dl-docs.py'), LAB / '.authoring/build.mjs',
              Path('outputs/ml-business-lab-18-tasks-20261015.zip'), LAB / 'MANIFEST.sha256.json']
    original = json.loads((ROOT / LAB / 'MANIFEST.sha256.json').read_text(encoding='utf-8'))
    for name, digest in original.items():
        path = LAB / name
        assert (ROOT / path).resolve().is_relative_to((ROOT / LAB).resolve())
        assert hashlib.sha256((ROOT / path).read_bytes()).hexdigest() == digest
        paths.append(path)
    now = datetime.now(ZoneInfo('America/Denver'))
    destination = ROOT / 'data/document-archives' / now.strftime('ml-dl-%Y%m%d-%H%M%S')
    destination.mkdir(parents=True, exist_ok=False)
    members = {path.as_posix(): (ROOT / path).read_bytes() for path in sorted(set(paths))}
    manifest = {'archived_at': now.isoformat(), 'source_git_head': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
                'scope': 'Discussion docs and prepared synthetic task inputs; not trained models or a production release',
                'members': {name: {'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()} for name, data in members.items()}}
    archive = destination / 'ml-dl-documents-and-18-trials.zip'
    with zipfile.ZipFile(archive, 'x', compression=zipfile.ZIP_DEFLATED) as bundle:
        for name, data in members.items():
            bundle.writestr(name, data)
        bundle.writestr('ARCHIVE_MANIFEST.json', json.dumps(manifest, ensure_ascii=False, indent=2))
    with zipfile.ZipFile(archive) as bundle:
        assert len(bundle.namelist()) == len(members)+1
        assert all(hashlib.sha256(bundle.read(name)).hexdigest() == meta['sha256'] for name, meta in manifest['members'].items())
    (destination / 'ARCHIVE_MANIFEST.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    (destination / 'archive.sha256').write_text(digest + '  ' + archive.name + '\n', encoding='ascii')
    print(json.dumps({'archive': str(archive), 'files': len(members)+1, 'sha256': digest}, ensure_ascii=False))


if __name__ == '__main__':
    main()
