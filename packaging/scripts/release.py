"""Assemble verified CI outputs without installing or rebuilding any package."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
from zipfile import ZipFile

from versioning import base, upstream, values

TAG = values['VERSION'] + '-' + values['RELEASE']
TARGETS = ('8', '9', '10')
PROFILES = ('hardened', 'compat')
ROLES = ('server', 'execution', 'client', 'devel')
DEBUG = ('debuginfo', 'debugsource', 'server-debuginfo', 'execution-debuginfo', 'client-debuginfo')


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def check_tag(tag):
    require(re.fullmatch(r'[0-9]{2}\.(0[1-9]|1[0-2])\.[0-9]{2}-[1-9][0-9]*', tag)
            and tag == TAG, 'Expected release tag ' + TAG)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def candidate(root, sha, el, profile):
    # A retry of only the failed jobs leaves earlier successful jobs intact.
    prefix = 'rocky%s-%s-%s-' % (el, profile, sha)
    attempts = [p for p in root.glob(prefix + '*') if re.fullmatch('[1-9][0-9]*', p.name[len(prefix):])]
    require(attempts, 'Missing CI artifact ' + prefix)
    path = max(attempts, key=lambda p: int(p.name[len(prefix):]))
    return path / 'compat' if profile == 'compat' else path


def bundle_name(el, profile):
    return 'openpbs-%s.%s.el%s.x86_64.zip' % (TAG, profile, el)


def read_bundle(bundle, sha, el, profile):
    """Validate the exact inventory before exposing any ZIP member to the signer."""
    evr = TAG + '.' + profile + '.el' + el
    binaries = {'RPMS/x86_64/openpbs-%s-%s.x86_64.rpm' % (role, evr)
                for role in ROLES + DEBUG}
    rpms = binaries | {'SRPMS/openpbs-' + evr + '.src.rpm'}
    manifest = 'manifests/build-info.json'
    expected = rpms | {manifest, 'COPYRIGHT', 'LICENSE'}
    if profile == 'compat':
        expected.add('manifests/vendor.json')
    with ZipFile(bundle) as z:
        require(sorted(z.namelist()) == sorted(expected | {'SHA256SUMS'}),
                'Unexpected bundle contents ' + evr)
        lines = z.read('SHA256SUMS').decode().splitlines()
        sums = dict(line.split('  ', 1)[::-1] for line in lines)
        require(len(lines) == len(expected) and sums.keys() == expected, 'Invalid checksum list ' + evr)
        info = json.loads(z.read(manifest))
        identity = dict(version=values['VERSION'], downstream_release=evr.split('-', 1)[1],
                        downstream_commit=sha, driver_commit=sha, upstream_commit=upstream,
                        downstream_dirty=False, profile=profile, architecture='x86_64',
                        build_result='success', verification_result='passed')
        for key, value in identity.items():
            require(info[key] == value, 'Unexpected %s in %s' % (key, evr))
        entries = {}
        for path in expected:
            data = z.read(path)
            require(digest(data) == sums[path], 'Checksum mismatch ' + path)
            if path in rpms:
                require(info['artifact_sha256'][path] == sums[path], 'Unverified RPM ' + path)
            entries[path] = data
    return entries, info


def stage_bundle(root, dist, sha, el, profile):
    directory = candidate(root, sha, el, profile)
    bundle = directory / bundle_name(el, profile)
    require(Path(str(bundle) + '.sha256').read_text().split() ==
            [digest(bundle.read_bytes()), bundle.name], 'Bundle checksum mismatch ' + bundle.name)
    entries, info = read_bundle(bundle, sha, el, profile)
    for path, data in entries.items():
        if path.endswith('.rpm'):
            require(data == (directory / path).read_bytes(), 'Unverified RPM ' + path)
    shutil.copyfile(str(bundle), str(dist / bundle.name))
    return info['source_sha256']


def prepare(root, dist, sha):
    check_tag(TAG)
    require(re.fullmatch('[0-9a-f]{40}', sha), 'Invalid commit')
    dist.mkdir(parents=True)
    sources = {stage_bundle(root, dist, sha, el, profile)
               for el in TARGETS for profile in PROFILES}
    require(len(sources) == 1, 'Packages have different source digests')
    print('Verified six bundles for', TAG, sha)


def render_docs(dist, sha, repo, run, fingerprint):
    for path in (dist / 'assets' / 'INSTALL.md', dist / 'notes.md'):
        text = (base / 'release' / (path.name + '.in')).read_text()
        for key, value in [('TAG', TAG), ('REPO', repo), ('SHA', sha), ('RUN', run),
                           ('FINGERPRINT', fingerprint)]:
            text = text.replace('@' + key + '@', value)
        path.write_text(text)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command')
    commands.add_parser('check-tag').add_argument('tag')
    stage = commands.add_parser('prepare')
    stage.add_argument('root', type=Path)
    stage.add_argument('dist', type=Path)
    args = parser.parse_args()
    if args.command == 'check-tag':
        check_tag(args.tag)
    elif args.command == 'prepare':
        prepare(args.root, args.dist, os.environ['GITHUB_SHA'])
    else:
        parser.error('select check-tag or prepare')
