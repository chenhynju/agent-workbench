"""Verify and stream rootfs into one deterministic archive for fast WSL transfer."""

import gzip
import hashlib
import io
import json
import sys
import tarfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
context = Path(sys.argv[1]).resolve()
if not context.is_relative_to(root / '.test-runs') or not context.name.startswith('ml-sandbox-'):
    raise ValueError('context_outside_test_workspace')
manifest = json.loads((context / 'rootfs-manifest.json').read_text())
rootfs = context / 'rootfs'
archive = context / 'rootfs.tar.gz'
with archive.open('wb') as output, gzip.GzipFile(filename='', mode='wb', fileobj=output, mtime=0) as compressed:
    with tarfile.open(fileobj=compressed, mode='w|') as tar:
        directories = set()
        for relative, expected in sorted(manifest['rootfs'].items()):
            path = (rootfs / relative).resolve()
            if not path.is_relative_to(rootfs.resolve()) or path.is_symlink():
                raise ValueError('unsafe_rootfs_path')
            contents = path.read_bytes()
            if hashlib.sha256(contents).hexdigest() != expected:
                raise ValueError('rootfs_hash_changed: ' + relative)
            for parent in reversed(Path(relative).parents):
                name = parent.as_posix()
                if name == '.' or name in directories:
                    continue
                info = tarfile.TarInfo(name)
                info.type = tarfile.DIRTYPE
                info.mode = 0o755
                tar.addfile(info)
                directories.add(name)
            info = tarfile.TarInfo(relative)
            info.size = len(contents)
            info.mode = 0o755 if relative == 'usr/bin/python3.12' or '.so' in Path(relative).name else 0o644
            tar.addfile(info, io.BytesIO(contents))
text = (context / 'Dockerfile').read_text()
if 'COPY rootfs /' not in text:
    raise ValueError('offline_dockerfile_required')
(context / 'Dockerfile').write_text(text.replace('COPY rootfs /', 'ADD rootfs.tar.gz /'), encoding='utf-8')
with (context / '.dockerignore').open('a', encoding='utf-8') as stream:
    stream.write('\nrootfs\nrootfs-archive.json\n')
(context / 'rootfs-archive.json').write_text(json.dumps({'sha256': hashlib.sha256(archive.read_bytes()).hexdigest(),
    'size': archive.stat().st_size, 'files': len(manifest['rootfs'])}, indent=2), encoding='utf-8')
print('Verified rootfs archive ready: ' + str(archive))
