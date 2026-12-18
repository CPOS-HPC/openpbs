"""Read the release identity without executing shell input."""
import os
from pathlib import Path
import re
import subprocess

base = Path(__file__).resolve().parents[1]
root = base.parent
values = dict(line.split('=', 1) for line in (base / 'VERSION').read_text().splitlines())
version = values['VERSION']
release = os.getenv('RELEASE') or values['RELEASE']
vendor = values['VENDOR']
upstream = (base / 'UPSTREAM').read_text().strip()
template = (base / 'packaging/rpm/openpbs.spec').read_text()
release_pattern = r'(?m)^%define pbs_release [1-9][0-9]*\.hpcf3%\{\?dist\}$'


def check_version():
    if not (re.fullmatch(r'\d\d\.(0[1-9]|1[0-2])\.\d\d', version)
            and vendor == 'hpcf3' and re.fullmatch('[1-9][0-9]*', release)
            and re.fullmatch('[1-9][0-9]*', values['RELEASE'])
            and re.fullmatch('[a-f0-9]{40}', upstream)):
        raise SystemExit('Invalid VERSION or UPSTREAM')
    if not re.search(r'AC_INIT\(\[OpenPBS\],\s*\['+re.escape(version)+r'\],',
                     (root / 'configure.ac').read_text()):
        raise SystemExit('AC_INIT version mismatch')
    for name in ['openpbs.spec', 'openpbs.spec.in', 'hpcf3/packaging/rpm/openpbs.spec']:
        lines = (root / name).read_text().splitlines()
        target = '@PBS_VERSION@' if name.endswith('.in') else version
        for macro, expected in [('pbs_version', target), ('pbs_release', values['RELEASE']+'.hpcf3%{?dist}')]:
            prefix = '%define '+macro+' '
            if [line for line in lines if line.startswith(prefix)] != [prefix+expected]:
                raise SystemExit(name+' mismatched '+macro)
    subprocess.check_call(['git', 'merge-base', '--is-ancestor', upstream, 'HEAD'], cwd=str(root))
    print('OpenPBS HPCF3 '+version+'-'+release+'.hpcf3.el8', flush=True)
