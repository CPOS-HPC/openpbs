"""Rehearse release signing with a disposable key. Optionally stage public test inputs for VMs."""
import argparse
import os
from pathlib import Path
import secrets
import shutil
import subprocess as sp
import sys
import tempfile

scripts = Path(__file__).resolve().parents[1] / 'scripts'
sys.path.insert(0, str(scripts))
from release import PROFILES, ROLES, TAG, TARGETS, bundle_name, read_bundle, require
from sign_release import PUBLIC_KEY, verify_rpm


def rehearse(source, temp):
    passphrase = secrets.token_hex(32)
    keyring = temp / 'keys'
    keyring.mkdir(mode=0o700)
    gpg = ['gpg', '--batch', '--quiet', '--homedir', str(keyring)]
    keygen = gpg + ['--pinentry-mode', 'loopback', '--passphrase-fd', '0']
    try:
        sp.run(keygen + ['--quick-generate-key', 'OpenPBS CI <test@example.invalid>',
                         'rsa2048', 'sign', '1d'], input=passphrase.encode(), check=True)
        listing = sp.check_output(gpg + ['--with-colons', '--list-keys']).decode().splitlines()
        fingerprint = next(row.split(':')[9] for row in listing if row.startswith('fpr:'))
        secret = sp.run(keygen + ['--armor', '--export-secret-keys', fingerprint],
                        input=passphrase.encode(), stdout=sp.PIPE, check=True).stdout.decode()
    finally:
        sp.run(['gpgconf', '--homedir', str(keyring), '--kill', 'gpg-agent'], check=False)
    env = dict(os.environ, RPM_GPG_PRIVATE_KEY=secret, RPM_GPG_PASSPHRASE=passphrase,
               RPM_GPG_FINGERPRINT=fingerprint)
    cmd = [sys.executable, '-B', str(scripts / 'sign_release.py'), str(source)]
    missing = sp.run(cmd + [str(temp / 'missing')], env=dict(env, RPM_GPG_PRIVATE_KEY=''),
                     stderr=sp.PIPE)
    require(missing.returncode and not (temp / 'missing').exists(), 'Missing key accepted')
    invalid = sp.run(cmd + [str(temp / 'wrong')], env=dict(env, RPM_GPG_FINGERPRINT='0' * 40),
                     stderr=sp.PIPE)
    require(invalid.returncode and b'fingerprint mismatch' in invalid.stderr, 'Wrong key check failed')
    sp.check_call(cmd + [str(temp / 'signed')], env=env)
    assets = temp / 'signed/assets'
    public = assets / PUBLIC_KEY
    verify_home = temp / 'verify'
    verify_home.mkdir()
    verify = ['gpg', '--homedir', str(verify_home), '--batch', '--no-autostart']
    sp.check_call(verify + ['--import', str(public)])
    signature = verify + ['--verify', str(assets / 'SHA256SUMS.asc')]
    sp.check_call(signature + [str(assets / 'SHA256SUMS')])
    altered = temp / 'changed'
    altered.write_bytes((assets / 'SHA256SUMS').read_bytes() + b'changed')
    require(sp.call(signature + [str(altered)], stderr=sp.DEVNULL), 'Modified checksum list accepted')
    sp.check_call(['sha256sum', '--quiet', '-c', 'SHA256SUMS'], cwd=str(assets))
    require(len(list(assets.iterdir())) == 34, 'Unexpected asset count')
    listed = (assets / 'SHA256SUMS').read_text().splitlines()
    require(len(listed) == 32 and {line.split('  ')[1] for line in listed} ==
            {p.name for p in assets.iterdir()} - {'SHA256SUMS', 'SHA256SUMS.asc'},
            'Incomplete release checksum list')
    db = temp / 'rpmdb'
    db.mkdir()
    sp.check_call(['rpmkeys', '--dbpath', str(db), '--import', str(public)])
    sha = env['GITHUB_SHA']
    rpm = temp / 'check.rpm'
    for el in TARGETS:
        for profile in PROFILES:
            name = bundle_name(el, profile)
            originals, before = read_bundle(source / name, sha, el, profile)
            signed, info = read_bundle(assets / name, sha, el, profile)
            require(info['rpm_signing_fingerprint'] == fingerprint, 'Wrong signing key')
            require(info['unsigned_artifact_sha256'] == before['artifact_sha256'], 'Lost build hashes')
            for path in signed:
                if path.endswith('.rpm'):
                    rpm.write_bytes(signed[path])
                    verify_rpm(db, rpm)
            for role in ROLES:
                filename = 'openpbs-%s-%s.%s.el%s.x86_64.rpm' % (role, TAG, profile, el)
                require((assets / filename).read_bytes() == signed['RPMS/x86_64/' + filename],
                        'Standalone RPM differs from bundle')
    rpm.write_bytes(originals['RPMS/x86_64/' + filename])
    try:
        verify_rpm(db, rpm)
    except ValueError:
        pass
    else:
        raise AssertionError('Unsigned RPM accepted')
    print('Disposable-key verification passed for six ZIPs, 24 role RPMs and 60 package signatures')
    return fingerprint


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    os.environ['LC_ALL'] = 'C.UTF-8'
    with tempfile.TemporaryDirectory(dir='/tmp', prefix='openpbs-sign-test-') as tmp:
        fingerprint = rehearse(args.source, Path(tmp))
        if args.output:
            shutil.copytree(Path(tmp) / 'signed', args.output)
            if 'GITHUB_OUTPUT' in os.environ:
                with open(os.environ['GITHUB_OUTPUT'], 'a') as out:
                    print('fingerprint=' + fingerprint, file=out)
