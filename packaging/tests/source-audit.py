"""Check every archive payload against the recorded downstream Git tree."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tarfile

root = Path(__file__).resolve().parents[2]
out = Path(sys.argv[1]) if len(sys.argv) > 1 else root / 'artifacts'
info = json.loads((out / 'manifests/build-info.json').read_text())
commit = info['downstream_commit']
upstream = (root / 'packaging/UPSTREAM').read_text().strip()
version = info['version']
prefix = 'openpbs-'+version
archive = out / 'SOURCES' / (prefix+'.tar.gz')


def git(*args):
    return subprocess.check_output(['git']+list(args), cwd=str(root))


if info['upstream_commit'] != upstream or git('rev-parse', commit).decode().strip() != commit:
    raise SystemExit('Reference mismatch')
git('merge-base', '--is-ancestor', upstream, commit)
if hashlib.sha256(archive.read_bytes()).hexdigest() != info['source_sha256']:
    raise SystemExit('Source hash mismatch')
expected = {}
for record in git('ls-tree', '-rz', commit).split(b'\0'):
    if not record:
        continue
    meta, path = record.split(b'\t', 1)
    mode, kind, sha = meta.split()
    if not path.startswith(b'packaging/'):
        expected[prefix+'/'+path.decode()] = (sha, mode)
with tarfile.open(str(archive)) as tar:
    for item in tar:
        if item.isdir():
            continue
        sha, mode = expected.pop(item.name)
        data = item.linkname.encode() if item.issym() else tar.extractfile(item).read()
        actual = hashlib.sha1(b'blob %d\0' % len(data)+data).hexdigest().encode()
        filemode = b'120000' if item.issym() else (b'100755' if item.mode & 0o111 else b'100644')
        if (actual, filemode) != (sha, mode):
            raise SystemExit('Git blob or mode mismatch '+item.name)
if expected:
    raise SystemExit('Missing archive paths '+str(list(expected)[:10]))
print('Verified archive contents and modes against', commit)
