"""Sign verified release bundles with a pinned key in an isolated keyring."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess as sp
import tempfile
from zipfile import ZipFile

from release import (PROFILES, ROLES, TARGETS, bundle_name, digest, read_bundle,
                     render_docs, require)

PUBLIC_KEY = 'RPM-GPG-KEY-openpbs.asc'


def checksums(entries):
    return ''.join(digest(entries[name]) + '  ' + name + '\n' for name in sorted(entries))


def verify_rpm(db, path):
    # rpmkeys can return success for an unsigned RPM with valid digests.
    result = sp.check_output(['rpmkeys', '--dbpath', str(db), '-Kv', str(path)])
    require(re.search(rb'RSA/SHA256 Signature, key ID [0-9a-fA-F]+: OK', result),
            'Missing valid RSA/SHA256 signature on ' + path.name)


def sign_bundle(bundle, assets, sha, el, profile, fingerprint, work, command):
    entries, info = read_bundle(bundle, sha, el, profile)
    rpms = {name: work / Path(name).name for name in entries if name.endswith('.rpm')}
    for name, path in rpms.items():
        path.write_bytes(entries[name])
    sp.check_call(command + [str(path) for path in rpms.values()])
    info['unsigned_artifact_sha256'] = info['artifact_sha256'].copy()
    info['rpm_signing_fingerprint'] = fingerprint
    for name, path in rpms.items():
        verify_rpm(work / 'rpmdb', path)
        data = path.read_bytes()
        require(data != entries[name], 'RPM was not signed ' + name)
        entries[name] = data
        info['artifact_sha256'][name] = digest(data)
        if path.name.startswith(tuple('openpbs-' + role + '-' + info['version'] + '-' for role in ROLES)):
            (assets / path.name).write_bytes(data)
    entries['manifests/build-info.json'] = (json.dumps(info, indent=2) + '\n').encode()
    with ZipFile(assets / bundle.name, 'w') as z:
        for name, data in sorted(entries.items()):
            z.writestr(name, data)
        z.writestr('SHA256SUMS', checksums(entries))
    read_bundle(assets / bundle.name, sha, el, profile)
    print('Signed and verified', bundle.name)


def sign(source, dist, work):
    # Remove secrets from the environment before invoking any child processes.
    secret = os.environ.pop('RPM_GPG_PRIVATE_KEY', '')
    password = os.environ.pop('RPM_GPG_PASSPHRASE', '')
    fingerprint = os.environ['RPM_GPG_FINGERPRINT'].strip().upper()
    require(secret and password and '\n' not in password and '\r' not in password,
            'Missing private key or invalid passphrase')
    require(re.fullmatch('[A-F0-9]{40}', fingerprint), 'Expected a full primary key fingerprint')
    sha = os.environ['GITHUB_SHA']
    assets = dist / 'assets'
    assets.mkdir(parents=True)
    password_file = work / 'passphrase'
    password_file.write_text(password)
    gpg = ['gpg', '--batch', '--no-tty', '--quiet', '--pinentry-mode', 'loopback',
           '--passphrase-file', str(password_file)]
    sp.run(gpg + ['--import'], input=secret.encode(), check=True)
    listing = sp.check_output(gpg + ['--with-colons', '--list-keys']).decode().splitlines()
    primary = [listing[i+1].split(':')[9] for i, row in enumerate(listing) if row.startswith('pub:')]
    require(primary == [fingerprint], 'Signing key fingerprint mismatch')
    public = assets / PUBLIC_KEY
    public.write_bytes(sp.check_output(gpg + ['--armor', '--export', fingerprint]))
    db = work / 'rpmdb'
    db.mkdir()
    sp.check_call(['rpmkeys', '--dbpath', str(db), '--import', str(public)])
    command = ['rpmsign', '--define', '__gpg /usr/bin/gpg',
               '--define', '_gpg_name ' + fingerprint, '--define', '_gpg_digest_algo sha256',
               '--define', '_gpg_sign_cmd_extra_args --batch --pinentry-mode loopback --passphrase-file '
               + str(password_file), '--addsign']
    for el in TARGETS:
        for profile in PROFILES:
            sign_bundle(source / bundle_name(el, profile), assets, sha, el, profile, fingerprint,
                        work, command)
    render_docs(dist, sha, os.environ['GITHUB_REPOSITORY'], os.environ['GITHUB_RUN_ID'], fingerprint)
    files = sorted(assets.iterdir())
    require(len(files) == 32, 'Incomplete signed release')
    sums = assets / 'SHA256SUMS'
    sums.write_text(''.join(digest(f.read_bytes()) + '  ' + f.name + '\n' for f in files))
    sp.check_call(gpg + ['--local-user', fingerprint, '--digest-algo', 'SHA256',
                         '--armor', '--detach-sign', str(sums)])
    sp.check_call(gpg + ['--verify', str(sums) + '.asc', str(sums)])
    print('Verified 60 signed RPMs and signed the release checksum list with', fingerprint)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('dist', type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    os.environ['LC_ALL'] = 'C.UTF-8'
    with tempfile.TemporaryDirectory(dir='/tmp', prefix='openpbs-sign-') as tmp:
        os.environ['GNUPGHOME'] = tmp
        try:
            sign(args.source, args.dist, Path(tmp))
        finally:
            sp.run(['gpgconf', '--kill', 'gpg-agent'], check=False)
