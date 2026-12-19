"""Rocky Linux native build driver. Run from the repository root via run.sh."""
import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess as sp
import sys
import tempfile
import zipfile

root = Path.cwd()
base = root / 'packaging'
from versioning import profile, check_version, version, release, rpm_release, template, release_pattern, upstream, native_dist
dist = native_dist()
out = root / 'artifacts'
if profile == 'compat':
    out = out / 'compat'
    if out.is_symlink():
        sys.exit('Refusing symlinked compat output')
pin = sp.check_output(['git', 'rev-parse', 'HEAD'], universal_newlines=True).strip()
slim = os.getenv('SLIM') or '0'
spec = out / 'SPECS/openpbs.spec'
sources = out / 'SOURCES'
archive = sources / ('openpbs-' + version + '.tar.gz')
patchdir = base / 'patches'
log = None


def require(ok, message):
    if not ok:
        raise SystemExit(message)


def query(*args):
    return sp.check_output(list(map(str, args)), universal_newlines=True).strip()


def run(*args, cwd=None):
    cmd = list(map(str, args))
    print('+', *cmd, flush=True, file=log or sys.stdout)
    try:
        sp.check_call(cmd, cwd=str(cwd or root), stdout=log, stderr=sp.STDOUT)
    except sp.CalledProcessError as error:
        if log:
            log.flush()
            sp.call(['tail', '-n', '15', log.name])
        raise SystemExit('Command failed (exit %d): %s' % (error.returncode, cmd[0]))


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1048576), b''):
            h.update(block)
    return h.hexdigest()


def check():
    require(re.fullmatch(r'/[A-Za-z0-9_./+-]+', str(root)), 'Unsafe rpmbuild path')
    check_version()
    require(not query('git', 'status', '--porcelain', '--untracked-files=normal'),
            'Build from a clean committed checkout')
    rocky = Path('/etc/rocky-release').read_text()
    major = dist[3:]
    required = '8.10' if major == '8' else major + '.'
    require(rocky.startswith('Rocky Linux release '+required) and os.uname().machine == 'x86_64'
            and query('rpm', '--eval', '%rhel') == major, 'Rocky release and RPM target disagree')
    for cmd in 'git gcc g++ make rpmbuild rpmspec rpm2cpio cpio readelf patch'.split():
        require(shutil.which(cmd), 'Missing ' + cmd)
    glibc = {'8': '2.28', '9': '2.34', '10': '2.39'}[major]
    require(query('getconf', 'GNU_LIBC_VERSION') == 'glibc '+glibc, 'Expected glibc '+glibc)
    pg = query('rpm', '-q', '--qf', '%{VERSION}', 'postgresql-contrib')
    if major == '8':
        require(pg == '10.23', 'Expected PostgreSQL 10.23 contrib in the EL8 build environment')
    if profile == 'compat':
        require(shutil.which('eu-readelf'), 'Install elfutils to inspect DWARF')
    print(pin, query('gcc', '-dumpfullversion'), query('rpm', '--version'), 'jobs', jobs)


def prepare():
    check()
    for directory in (sources, spec.parent):
        if directory.exists():
            shutil.rmtree(str(directory))
        directory.mkdir()
    with tempfile.TemporaryDirectory(dir=str(out)) as tmp:
        tar = Path(tmp) / 'src.tar'
        run('git', 'archive', '--prefix=openpbs-'+version+'/', '-o', tar, pin, '.', ':(exclude)packaging')
        if epoch != query('git', 'show', '-s', '--format=%ct', pin):
            run('tar', '-xf', tar, '-C', tmp)
            run('tar', '--sort=name', '--mtime=@'+epoch, '--owner=0', '--group=0',
                '-cf', tar, '-C', tmp, 'openpbs-'+version)
        with archive.open('wb') as target:
            sp.check_call(['gzip', '-nc', str(tar)], stdout=target)
        tree = Path(tmp) / ('openpbs-' + version)
        text = re.sub(release_pattern, '%define pbs_release '+rpm_release+'%{?dist}', template)
        if profile == 'compat':
            require(text.count('%set_build_flags\n') == 1, 'Unexpected flag setup')
            text = text.replace('%set_build_flags\n', (base / 'rpm/official-flags.inc').read_text())
        names, hashes, declarations, applications = [], set(), [], []
        for line in (patchdir / 'series').read_text().splitlines():
            name = line.strip()
            if not name or name.startswith('#'):
                continue
            require(re.fullmatch(r'[0-9]{4}-(local|backport)-[A-Za-z0-9_.-]+\.patch', name),
                    'Invalid patch name: '+name)
            path = patchdir / name
            require(not path.is_symlink() and digest(path) not in hashes, 'Duplicate or symlink: '+name)
            hashes.add(digest(path))
            if not names:
                run('tar', '-xf', tar, '-C', tmp)
                run('git', 'init', '-q', cwd=tree)
            for flags in (['--check'], []):
                run('git', 'apply', *flags, path, cwd=tree)
            shutil.copyfile(str(path), str(sources / name))
            names.append(name)
            declarations.append('Patch%d: %s' % (len(names), name))
            applications.append('%%patch%d -p1 -F0' % len(names))
        for marker, lines in [('declarations', declarations), ('applications', applications)]:
            anchor = '# RPM patch ' + marker
            require(text.count(anchor) == 1, 'Missing SPEC marker')
            text = text.replace(anchor, '\n'.join([anchor]+lines))
        spec.write_text(text)
    (out / 'manifests/source.txt').write_text(pin+'\n'+digest(archive)+'  '+archive.name+'\n')
    return names


def build(action):
    rebuild = action == 'rebuild'
    work = out / 'rebuild' if rebuild else out
    source_commit = pin
    if rebuild:
        check()
        srpm = out / ('SRPMS/openpbs-%s-%s.src.rpm' % (version, rpm_release+dist))
        require(srpm.is_file(), 'Build the requested SRPM first')
        prior = json.loads((out / 'manifests/build-info.json').read_text())
        require(prior.get('profile', 'hardened') == profile, 'Wrong SRPM profile')
        require(prior['artifact_sha256'].get(str(srpm.relative_to(out))) == digest(srpm),
                'SRPM differs from build manifest')
        source_commit = prior['downstream_commit']
        require(re.fullmatch('[0-9a-f]{40}', source_commit) and prior['upstream_commit'] == upstream,
                'Invalid SRPM provenance')
        run('git', 'merge-base', '--is-ancestor', source_commit, pin)
        run('git', 'diff', '--exit-code', source_commit, pin, '--', '.', ':(exclude)packaging')
        os.environ['SOURCE_DATE_EPOCH'] = str(prior['source_date_epoch'])
        if work.exists():
            shutil.rmtree(str(work))
        work.mkdir()
        payload = dict(line.split() for line in query('rpm', '-qp', '--qf',
                       '[%{FILENAMES} %{FILEDIGESTS}\\n]', srpm).splitlines())
        patches = query('rpm', '-qp', '--qf', '[%{PATCH}\\n]', srpm).splitlines()
        source_hash = payload[archive.name]
    else:
        patches = prepare()
        source_hash = digest(archive)
    for sub in ('BUILD', 'BUILDROOT', 'RPMS', 'SRPMS'):
        if (work / sub).exists():
            shutil.rmtree(str(work / sub))
    info = dict(profile=profile, upstream_repository='https://github.com/openpbs/openpbs',
                upstream_ref='master', upstream_commit=upstream, version=version,
                downstream_commit=source_commit, driver_commit=pin,
                downstream_dirty=bool(query('git', 'status', '--porcelain')),
                downstream_release=rpm_release+dist, source_date_epoch=int(os.environ['SOURCE_DATE_EPOCH']),
                build_timestamp_utc=datetime.datetime.now(datetime.timezone.utc).isoformat().replace('+00:00', 'Z'),
                os_release=Path('/etc/rocky-release').read_text().strip(),
                architecture=os.uname().machine, gcc_version=query('gcc', '--version').splitlines()[0],
                rpm_version=query('rpm', '--version'), jobs=int(jobs), slim=slim == '1',
                configure_options=['PBS_VERSION='+version, '--prefix=/opt/pbs',
                                   '--with-pbs-server-home=/var/spool/pbs', '--with-database-user=postgres'],
                applied_patches=patches, source_sha256=source_hash, artifact_sha256={},
                build_result='failed', verification_result='pending')
    record = work / 'manifests'
    record.mkdir(exist_ok=True)
    report = record / 'build-info.json'
    report.write_text(json.dumps(info, indent=2)+'\n')
    args = ['rpmbuild', '--define', '_topdir '+str(work), '--define', '_smp_mflags -j'+jobs]
    if action == 'rpm' and dist == '.el10':
        # RPM 4.19 runs rmbuild after -ba. Keep generated files for the audit below.
        args.append('--noclean')
    if slim == '1':
        args += ['--define', 'debug_package %{nil}']
    if dist == '.el8' and action != 'srpm' and sp.call(['rpm', '-q', '--quiet', 'libtool-ltdl-devel']) != 0:
        args[0] = base / 'scripts/rocky8-local.sh'
    run(*args, *(['--rebuild', srpm] if rebuild else ['-bs' if action == 'srpm' else '-ba', spec]))
    if profile == 'compat' and action != 'srpm':
        log.flush()
        calls = [shlex.split(line)[2:] for line in Path(log.name).read_text(errors='replace').splitlines()
                 if line.startswith('+ ../configure ')]
        require(calls == [info['configure_options']], 'Unexpected configure arguments: '+str(calls))
    if action == 'rpm':
        generated = work / 'BUILD' / ('openpbs-'+version) / 'build'
        require('#define PBS_VERSION "'+version+'"' in (generated / 'src/include/pbs_version.h').read_text(),
                'Generated PBS_VERSION mismatch')
        require('PACKAGE_VERSION = '+version in (generated / 'Makefile').read_text(),
                'Generated PACKAGE_VERSION mismatch')
        require('%define pbs_version '+version in (generated / 'openpbs.spec').read_text(),
                'Generated SPEC mismatch')
        makefile = (generated / 'Makefile').read_text()
        if dist in ('.el9', '.el10'):
            require('PYTHON = /usr/bin/python3' in makefile.splitlines(), 'Unexpected Python interpreter')
        info['effective_flags'] = {key: re.search('^'+key+' = *(.*)$', makefile, re.M).group(1)
                                   for key in ('CFLAGS', 'CXXFLAGS', 'CPPFLAGS', 'LDFLAGS', 'hwloc_lib')}
        if profile == 'compat':
            require(info['effective_flags'] == dict(CFLAGS='-g -O2', CXXFLAGS='-g -O2',
                    CPPFLAGS='', LDFLAGS='', hwloc_lib='-lhwloc'), 'Official build flags changed')
    files = sorted(list(work.glob('RPMS/*/*.rpm')) + list(work.glob('SRPMS/*.rpm')))
    require(files, 'No packages built')
    if not rebuild:
        files += sorted(sources.iterdir()) + [spec]
    info['artifact_sha256'] = {str(f.relative_to(work)): digest(f) for f in files}
    (work / 'checksums').mkdir(exist_ok=True)
    (work / 'checksums/SHA256SUMS').write_text(''.join(
        h+'  '+p+'\n' for p, h in info['artifact_sha256'].items()))
    info['build_result'] = 'success'
    report.write_text(json.dumps(info, indent=2)+'\n')
    if not rebuild:
        run(sys.executable, base / 'tests/source-audit.py', out)
    if rebuild:
        run(sys.executable, base / 'scripts/verify.py', work, srpm)


def bundle():
    name = 'openpbs-%s-%s.x86_64.zip' % (version, rpm_release+dist)
    files = sorted(out.glob('RPMS/x86_64/*.rpm')) + sorted(out.glob('SRPMS/*.src.rpm'))
    files.append(out / 'manifests/build-info.json')
    if profile == 'compat':
        files.append(out / 'manifests/vendor.json')
    entries = [(f, str(f.relative_to(out))) for f in files]
    entries += [(root / item, item) for item in ('COPYRIGHT', 'LICENSE')]
    checksums = ''.join(digest(f)+'  '+path+'\n' for f, path in entries)
    with tempfile.TemporaryDirectory(dir=str(out)) as tmp:
        archive = Path(tmp) / name
        with zipfile.ZipFile(str(archive), 'w') as package:
            for f, path in entries:
                package.write(str(f), path)
            package.writestr('SHA256SUMS', checksums)
        with zipfile.ZipFile(str(archive)) as package:
            require(package.testzip() is None, 'ZIP integrity failure')
        archive.replace(out / name)
    (out / (name+'.sha256')).write_text(digest(out / name)+'  '+name+'\n')
    print('Bundle:', out / name, flush=True)


action = sys.argv[1]
if action in ('version', 'check-version'):
    check_version()
    sys.exit()
lock = os.open(str(base), os.O_RDONLY)
fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
if action == 'clean':
    if out.exists():
        require((out / '.openpbs-build').is_file(), 'Unmanaged artifacts directory')
        for child in out.iterdir():
            if child.name in ("vm", "official", "compat"):
                continue
            if child.is_dir() and not child.is_symlink():
                shutil.rmtree(str(child))
            else:
                child.unlink()
        if any(out.iterdir()):
            (out / ".openpbs-build").touch()
        else:
            out.rmdir()
    sys.exit()
require(re.fullmatch('[1-9][0-9]*', release) and slim in ('0', '1'), 'Invalid RELEASE or SLIM')
if profile == 'compat':
    require(slim == '0', 'The official profile requires debug packages')
epoch = os.getenv('SOURCE_DATE_EPOCH') or query('git', 'show', '-s', '--format=%ct', pin)
require(epoch.isdigit(), 'Invalid SOURCE_DATE_EPOCH')
os.environ['SOURCE_DATE_EPOCH'] = epoch
memory = int(re.search(r'MemAvailable:\s+(\d+)', Path('/proc/meminfo').read_text())[1])
jobs = os.getenv('JOBS') or str(max(1, min(len(os.sched_getaffinity(0)), memory//2097152, 16)))
require(re.fullmatch('[1-9][0-9]*', jobs), 'Invalid JOBS')
if action == 'check':
    check()
    sys.exit()
if profile == 'compat' and not out.parent.exists():
    out.parent.mkdir()
    (out.parent / '.openpbs-build').touch()
require(not out.exists() or (out / '.openpbs-build').is_file() or not any(out.iterdir()),
        'Refusing to reuse unmanaged artifacts directory')
out.mkdir(parents=True, exist_ok=True)
require(not any(p.is_symlink() for p in out.iterdir()), 'Unexpected symlink in artifacts')
(out / '.openpbs-build').touch()
for d in ('logs', 'manifests', 'checksums'):
    (out / d).mkdir(exist_ok=True)
if action == 'source':
    prepare()
elif action in ('rpm', 'srpm', 'rebuild', 'verify', 'compare', 'bundle'):
    filename = {'rpm': 'build', 'srpm': 'srpm'}.get(action, action)+'.log'
    print('Log:', out / 'logs' / filename, flush=True)
    with (out / 'logs' / filename).open('w') as log:
        if action in ('verify', 'compare', 'bundle'):
            run(sys.executable, base / 'tests/source-audit.py', out)
            run(sys.executable, base / 'scripts/verify.py', out, 'compare' if action == 'compare' else 'verify')
            if action == 'bundle':
                bundle()
        else:
            build(action)
else:
    sys.exit('Unknown action')
