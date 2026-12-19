"""Read the release identity without executing shell input."""
import os
from pathlib import Path
import re
import subprocess

base = Path(__file__).resolve().parents[1]
root = base.parent
values = dict(line.split('=', 1) for line in (base / 'VERSION').read_text().splitlines())
version = values['VERSION']
profile = os.getenv('PROFILE') or 'hardened'
if profile == 'official':  # Legacy command-line alias
    profile = 'compat'
if profile not in ('hardened', 'compat'):
    raise SystemExit('Expected PROFILE=hardened or compat')
release = os.getenv('RELEASE') or values['RELEASE']
rpm_release = release+'.'+profile
upstream = (base / 'UPSTREAM').read_text().strip()
template = (base / 'rpm/openpbs.spec').read_text()
release_pattern = r'(?m)^%define pbs_release [1-9][0-9]*\.hardened%\{\?dist\}$'


def native_dist():
    dist = subprocess.check_output(['rpm', '--eval', '%{?dist}'], universal_newlines=True).strip()
    if dist not in ('.el8', '.el9', '.el10'):
        raise SystemExit('Expected native EL8, EL9 or EL10 RPM macros')
    return dist


def check_version():
    if not (re.fullmatch(r'\d\d\.(0[1-9]|1[0-2])\.\d\d', version)
            and re.fullmatch('[1-9][0-9]*', release)
            and re.fullmatch('[1-9][0-9]*', values['RELEASE'])
            and re.fullmatch('[a-f0-9]{40}', upstream)):
        raise SystemExit('Invalid VERSION or UPSTREAM')
    if not re.search(r'AC_INIT\(\[OpenPBS\],\s*\['+re.escape(version)+r'\],',
                     (root / 'configure.ac').read_text()):
        raise SystemExit('AC_INIT version mismatch')
    for name in ['openpbs.spec', 'openpbs.spec.in', 'packaging/rpm/openpbs.spec']:
        lines = (root / name).read_text().splitlines()
        target = '@PBS_VERSION@' if name.endswith('.in') else version
        for macro, expected in [('pbs_version', target), ('pbs_release', values['RELEASE']+'.hardened%{?dist}')]:
            prefix = '%define '+macro+' '
            if [line for line in lines if line.startswith(prefix)] != [prefix+expected]:
                raise SystemExit(name+' mismatched '+macro)
    subprocess.check_call(['git', 'merge-base', '--is-ancestor', upstream, 'HEAD'], cwd=str(root))
    print('OpenPBS '+version+'-'+rpm_release+native_dist(), flush=True)
