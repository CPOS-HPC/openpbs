"""Inspect RPMs without executing their payloads on the build host."""
import difflib
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess as sp
import sys
import tempfile

import rpm
from versioning import profile, rpm_release, version, check_version, upstream, native_dist

work = Path(sys.argv[1])
mode = sys.argv[2]
reports = work / 'manifests'
report = reports / 'build-info.json'
info = json.loads(report.read_text())
check_version()
if info.get('profile', 'hardened') != profile:
    raise SystemExit('Wrong build profile')
if info['version'] != version or info['upstream_commit'] != upstream:
    raise SystemExit('Manifest version or upstream mismatch')
release = info['downstream_release']
if release != rpm_release+native_dist():
    raise SystemExit('Unexpected downstream release')
roles = {'server', 'execution', 'client', 'devel'}
debug = {'debuginfo', 'debugsource', 'server-debuginfo', 'client-debuginfo', 'execution-debuginfo'}
fmt = '[%{FILENAMES}|%{FILEMODES:perms}|%{FILEUSERNAME}|%{FILEGROUPNAME}|%{FILEFLAGS:fflags}|%{FILELINKTOS}\\n]'


def require(ok, message):
    if not ok:
        raise SystemExit(message)


def query(*args):
    return sp.check_output(list(map(str, args)), universal_newlines=True)


def metadata(p):
    data = {}
    for flag in ('-qip', '-qlp', '-qpR', '--provides', '--conflicts', '--obsoletes', '--scripts', '-K'):
        args = ['rpm', '-qp', flag] if flag.startswith('--') else ['rpm', flag]
        data[flag] = query(*args, p)
        print(p.name, flag, data[flag])
    data['permissions'] = query('rpm', '-qp', '--qf', fmt, p)
    print(data['permissions'])
    return data


def elf(p, compare=False):
    result = []
    with tempfile.TemporaryDirectory() as tmp:
        with sp.Popen(['rpm2cpio', str(p)], stdout=sp.PIPE) as proc:
            sp.check_call(['cpio', '-idm', '--quiet', '--no-absolute-filenames'], cwd=tmp, stdin=proc.stdout)
            require(proc.wait() == 0, 'rpm2cpio failed')
        for f in sorted((Path(tmp) / 'opt/pbs').rglob('*')):
            if f.is_symlink() or not f.is_file():
                continue
            with f.open('rb') as src:
                if src.read(4) != b'\x7fELF':
                    continue
            name = str(f.relative_to(tmp))
            notes = query('readelf', '-n', f)
            require('Build ID:' in notes, 'Missing build ID '+name)
            print(name, re.search('Build ID: .*', notes)[0])
            dynamic = query('readelf', '-d', f)
            for dep in re.findall(r'\((?:NEEDED|SONAME)\).*?\[(.*?)\]', dynamic):
                result.append(name+' '+dep)
            if compare:
                for line in query('nm', '-D', '--defined-only', f).splitlines():
                    result.append(name+' '+' '.join(line.split()[1:]))
    require(result, 'No dynamic ELF entries in '+p.name)
    return '\n'.join(sorted(result))+'\n'


def inspect(role, data):
    rows = [row.split('|') for row in data['permissions'].splitlines()]
    files = {row[0]: row[1:] for row in rows}
    suid = set()
    for name, perms, owner, group, flags, link in rows:
        require(owner == group == 'root', 'Unexpected owner '+name)
        require(re.fullmatch(r'/opt/pbs(?:/.*)?|/etc/profile.d/pbs\.(?:csh|sh)|/usr/lib/(?:\.build-id(?:/.*)?|systemd/system/pbs.service)|/usr/share/(?:doc|licenses)/openpbs-[^/]+(?:/.*)?', name),
                'Unexpected path '+name)
        if perms[3] in 'sS' or perms[6] in 'sS':
            require(perms == '-rwsr-xr-x', 'Unexpected special mode '+name)
            suid.add(name)
    if role == 'devel':
        require('/opt/pbs/include/pbs_ifl.h' in files and not suid, 'Bad devel files')
        return
    required = {'/opt/pbs/sbin/pbs_iff'}
    if role != 'client':
        required.add('/opt/pbs/sbin/pbs_rcp')
    require(suid == required, 'Unexpected setuid files '+str(suid))
    for tool in ('qstat', 'qsub', 'qmgr', 'pbsnodes'):
        require('/opt/pbs/bin/'+tool in files, 'Missing '+tool)
    for tool in ('pbs_server.bin', 'pbs_comm', 'pbs_sched', 'pbs_mom'):
        expected = role == 'server' or (role == 'execution' and tool == 'pbs_mom')
        require(('/opt/pbs/sbin/'+tool in files) == expected, 'Incorrect placement '+tool)
    for hook in ('pbs_cgroups', 'pbs_cgroups_v2'):
        for suffix in ('.HK', '.PY', '.CF'):
            path = '/opt/pbs/lib/python/altair/pbs_hooks/' + hook + suffix
            require((path in files) == (role == 'server'), 'Incorrect hook placement '+path)
    unit = '/usr/lib/systemd/system/pbs.service'
    require((unit in files) == (role != 'client'), 'Incorrect unit placement')
    if unit in files:
        require(files[unit][0] == '-rw-r--r--' and 'pbs_posttrans' in data['--scripts'], unit)
    for ext in ('sh', 'csh'):
        require(files['/etc/profile.d/pbs.'+ext][3] == 'cn', 'Expected config(noreplace)')
    require('pbs_postinstall '+role in data['--scripts'] and 'pbs_preuninstall' in data['--scripts'],
            'Missing lifecycle script')
    require('cjson' in data['-qpR'].splitlines(), 'Missing cjson')
    if role != 'client':
        require('chkconfig' in data['-qpR'].splitlines(), 'Missing chkconfig')
    require('libc.so.6' in data['-qpR'], 'Missing ELF dependencies')
    db = rpm.TransactionSet()
    for dep in data['-qpR'].splitlines():
        if '.so' in dep and '(64bit)' in dep and dep not in data['--provides'].splitlines():
            require(len(db.dbMatch('providename', dep)), 'Unresolved ELF requirement '+dep)
    if role == 'server':
        require('postgresql-server >= 9.1' in data['-qpR'], 'Missing PostgreSQL dependency')
    for other in roles - {role, 'devel'}:
        require('openpbs-'+other in data['--conflicts'].splitlines(), 'Missing conflict '+other)


def compare(role, data, p):
    old = Path(os.environ['OFFICIAL']).resolve() / ('openpbs-'+role+'-23.06.06-0.x86_64.rpm')
    require(query('rpm', '-qp', '--qf', '%{NAME}-%{VERSION}-%{RELEASE}.%{ARCH}.rpm', old) == old.name,
            'Wrong reference package')
    before = metadata(old)
    if role != 'devel':
        before['ABI'] = elf(old, True)
        data['ABI'] = elf(p, True)
    with (reports / (role+'.diff')).open('w') as diff:
        for key in data:
            if key not in ('-qip', '-K'):
                diff.writelines(difflib.unified_diff(before[key].splitlines(True),
                                data[key].splitlines(True), 'official/'+key, 'downstream/'+key))


require(info['build_result'] == 'success', 'Incomplete build')
if mode != 'compare':
    info['verification_result'] = 'failed'
    report.write_text(json.dumps(info, indent=2)+'\n')
else:
    require(os.getenv('OFFICIAL'), 'Specify OFFICIAL=/directory/with/reference/rpms')
for filename, expected_hash in info['artifact_sha256'].items():
    require(hashlib.sha256((work / filename).read_bytes()).hexdigest() == expected_hash,
            'Manifest digest mismatch '+filename)
sp.check_call(['sha256sum', '-c', 'checksums/SHA256SUMS'], cwd=str(work))
evrs = [('0', '23.06.06', '0'), ('0', '26.12.01', '1.local.el8'),
        ('0', '26.12.01', '2.el8'), ('0', '26.12.01', '3.el8'),
        ('0', '26.12.01', '4.compat.el8'), ('0', '26.12.01', '4.hardened.el8'),
        ('0', '26.12.01', '5.compat.el8'), ('0', '26.12.02', '1.compat.el8'),
        ('0', '26.12.02', '1.hardened.el8'), ('0', '26.12.03', '1.compat.el8'),
        ('0', '26.12.03', '1.hardened.el8'), ('0', '26.12.04', '1.compat.el8'),
        ('0', '26.12.04', '1.hardened.el8'), ('0', '26.12.05', '1.compat.el8'),
        ('0', '26.12.05', '1.hardened.el8'), ('0', '26.12.06', '1.compat.el8'),
        ('0', '26.12.06', '1.hardened.el8'), ('0', '26.12.07', '1.compat.el8'),
        ('0', '26.12.07', '1.hardened.el8'), ('0', '26.12.08', '1.compat.el8'),
        ('0', '26.12.08', '1.hardened.el8')]
for a, b in zip(evrs, evrs[1:]):
    require(rpm.labelCompare(a, b) < 0, 'EVR failure')
    print('EVR OK', a, '<', b)
packages = sorted(work.glob('RPMS/*/*.rpm'))
expected = roles if info['slim'] else roles | debug
require({p.name for p in packages} == {'openpbs-'+r+'-'+version+'-'+release+'.x86_64.rpm'
                                       for r in expected}, 'Unexpected binary package set')
srpm = work / ('SRPMS/openpbs-'+version+'-'+release+'.src.rpm') if mode in ('verify', 'compare') else Path(mode)
with (reports / 'packages.txt').open('w') as listing, (reports / 'dependencies.txt').open('w') as deps:
    for p in packages+[srpm]:
        name, v, r, arch, epoch, source = query('rpm', '-qp', '--qf',
            '%{NAME} %{VERSION} %{RELEASE} %{ARCH} %{EPOCH} %{SOURCEPACKAGE}', p).split()
        require((v, r, arch, epoch) == (version, release, 'x86_64', '(none)') and
                p.name == name+'-'+v+'-'+r+('.src.rpm' if source == '1' else '.x86_64.rpm'), p.name)
        print(p.name, p.stat().st_size, hashlib.sha256(p.read_bytes()).hexdigest(), file=listing)
        data = metadata(p)
        print(p.name, data['-qpR'], sep='\n', file=deps)
        role = name[8:]
        if p == srpm:
            hashes = dict(line.split() for line in query('rpm', '-qp', '--qf',
                          '[%{FILENAMES} %{FILEDIGESTS}\\n]', p).splitlines())
            tar = 'openpbs-'+version+'.tar.gz'
            require(set(hashes) == {tar, 'openpbs.spec', *info['applied_patches']}
                    and hashes[tar] == info['source_sha256'], 'SRPM payload mismatch')
            if mode in ('verify', 'compare'):
                for f, h in hashes.items():
                    path = work / ('SPECS' if f == 'openpbs.spec' else 'SOURCES') / f
                    require(hashlib.sha256(path.read_bytes()).hexdigest() == h, 'SRPM mismatch '+f)
        elif role in roles:
            inspect(role, data)
            if role != 'devel':
                print(elf(p), file=deps)
            if mode == 'compare':
                compare(role, data, p)
if info.get('profile') == 'compat':
    sp.check_call([sys.executable, str(Path(__file__).with_name('vendor.py')),
                   str(work / 'RPMS/x86_64'), version+'-'+release, str(reports / 'vendor.json')])
if mode != 'compare':
    info['verification_result'] = 'passed'
    report.write_text(json.dumps(info, indent=2)+'\n')
print('Verification passed')
