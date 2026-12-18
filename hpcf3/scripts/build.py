"""EL8 native build driver. Run from the repository root via run.sh."""
import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess as sp
import sys
import tempfile

root = Path.cwd()
base = root / 'hpcf3'
out = root / 'artifacts'
pin = 'be361a18ef37652bece0811ec709f0fe4fc52710'
version = (base / 'VERSION').read_text().strip()
template = (base / 'packaging/rpm/openpbs.spec').read_text()
release_pattern = r'(?m)^%define pbs_release 0\.hpcf3\.([1-9][0-9]*)%\{\?dist\}$'
default_release, = re.findall(release_pattern, template)
release = os.getenv('RELEASE') or default_release
slim = os.getenv('SLIM') or '0'
spec = out / 'SPECS/openpbs.spec'
sources = out / 'SOURCES'
archive = sources / ('openpbs-' + version + '.tar.gz')
patchdir = base / 'packaging/patches'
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
    require(version == '23.06.06' and query('git', 'rev-parse', 'v'+version+'^{}') == pin,
            'Unexpected upstream version or tag')
    require('Rocky Linux release 8.10' in Path('/etc/rocky-release').read_text()
            and os.uname().machine == 'x86_64' and query('rpm', '--eval', '%dist') == '.el8',
            'Expected Rocky 8.10 x86_64 and EL8 RPM macros')
    for cmd in 'git gcc g++ make rpmbuild rpmspec rpm2cpio cpio readelf patch'.split():
        require(shutil.which(cmd), 'Missing ' + cmd)
    require(query('getconf', 'GNU_LIBC_VERSION') == 'glibc 2.28', 'Expected glibc 2.28')
    require(query('rpm', '-q', '--qf', '%{VERSION}', 'postgresql-contrib') == '10.23',
            'Expected PostgreSQL 10.23 contrib in the build environment')
    print(pin, query('gcc', '-dumpfullversion'), query('rpm', '--version'), 'jobs', jobs)


def prepare():
    check()
    for directory in (sources, spec.parent):
        if directory.exists():
            shutil.rmtree(str(directory))
        directory.mkdir()
    with tempfile.TemporaryDirectory(dir=str(out)) as tmp:
        tar = Path(tmp) / 'src.tar'
        run('git', 'archive', '--prefix=openpbs-'+version+'/', '-o', tar, pin)
        if epoch != query('git', 'show', '-s', '--format=%ct', pin):
            run('tar', '-xf', tar, '-C', tmp)
            run('tar', '--sort=name', '--mtime=@'+epoch, '--owner=0', '--group=0',
                '-cf', tar, '-C', tmp, 'openpbs-'+version)
        with archive.open('wb') as target:
            sp.check_call(['gzip', '-nc', str(tar)], stdout=target)
        tree = Path(tmp) / ('openpbs-' + version)
        text = re.sub(release_pattern, '%define pbs_release 0.hpcf3.'+release+'%{?dist}', template)
        names, hashes, declarations, applications = [], set(), [], []
        for line in (patchdir / 'series').read_text().splitlines():
            name = line.strip()
            if not name or name.startswith('#'):
                continue
            require(re.fullmatch(r'[0-9]{4}-(hpcf3|backport)-[A-Za-z0-9_.-]+\.patch', name),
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
            anchor = '# HPCF3 patch ' + marker
            require(text.count(anchor) == 1, 'Missing SPEC marker')
            text = text.replace(anchor, '\n'.join([anchor]+lines))
        spec.write_text(text)
    (out / 'manifests/source.txt').write_text(pin+'\n'+digest(archive)+'  '+archive.name+'\n')
    return names


def build(action):
    rebuild = action == 'rebuild'
    work = out / 'rebuild' if rebuild else out
    if rebuild:
        check()
        srpm = out / ('SRPMS/openpbs-%s-0.hpcf3.%s.el8.src.rpm' % (version, release))
        require(srpm.is_file(), 'Build the requested SRPM first')
        prior = json.loads((out / 'manifests/build-info.json').read_text())
        require(prior['artifact_sha256'].get(str(srpm.relative_to(out))) == digest(srpm),
                'SRPM differs from build manifest')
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
    info = dict(upstream_repository='https://github.com/openpbs/openpbs',
                upstream_tag='v'+version, upstream_commit=pin,
                downstream_commit=query('git', 'rev-parse', 'HEAD'),
                downstream_dirty=bool(query('git', 'status', '--porcelain')),
                downstream_release='0.hpcf3.'+release+'.el8', source_date_epoch=int(epoch),
                build_timestamp_utc=datetime.datetime.utcnow().isoformat()+'Z',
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
    if slim == '1':
        args += ['--define', 'debug_package %{nil}']
    if action != 'srpm' and sp.call(['rpm', '-q', '--quiet', 'libtool-ltdl-devel']) != 0:
        args[0] = base / 'scripts/rocky8-local.sh'
    run(*args, *(['--rebuild', srpm] if rebuild else ['-bs' if action == 'srpm' else '-ba', spec]))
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
    if rebuild:
        run(sys.executable, base / 'scripts/verify.py', work, srpm)


action = sys.argv[1]
lock = os.open(str(base), os.O_RDONLY)
fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
if action == 'clean':
    if out.exists():
        require((out / '.hpcf3').is_file(), 'Unmanaged artifacts directory')
        shutil.rmtree(str(out))
    sys.exit()
require(re.fullmatch('[1-9][0-9]*', release) and slim in ('0', '1'), 'Invalid RELEASE or SLIM')
epoch = os.getenv('SOURCE_DATE_EPOCH') or query('git', 'show', '-s', '--format=%ct', pin)
require(epoch.isdigit(), 'Invalid SOURCE_DATE_EPOCH')
os.environ['SOURCE_DATE_EPOCH'] = epoch
memory = int(re.search(r'MemAvailable:\s+(\d+)', Path('/proc/meminfo').read_text())[1])
jobs = os.getenv('JOBS') or str(max(1, min(len(os.sched_getaffinity(0)), memory//2097152, 16)))
require(re.fullmatch('[1-9][0-9]*', jobs), 'Invalid JOBS')
if action == 'check':
    check()
    sys.exit()
require(not out.exists() or (out / '.hpcf3').is_file() or not any(out.iterdir()),
        'Refusing to reuse unmanaged artifacts directory')
out.mkdir(exist_ok=True)
require(not any(p.is_symlink() for p in out.iterdir()), 'Unexpected symlink in artifacts')
(out / '.hpcf3').touch()
for d in ('logs', 'manifests', 'checksums'):
    (out / d).mkdir(exist_ok=True)
if action == 'source':
    prepare()
elif action in ('rpm', 'srpm', 'rebuild', 'verify', 'compare'):
    filename = {'rpm': 'build', 'srpm': 'srpm'}.get(action, action)+'.log'
    print('Log:', out / 'logs' / filename, flush=True)
    with (out / 'logs' / filename).open('w') as log:
        if action in ('verify', 'compare'):
            run(sys.executable, base / 'scripts/verify.py', out, action)
        else:
            build(action)
else:
    sys.exit('Unknown action')
