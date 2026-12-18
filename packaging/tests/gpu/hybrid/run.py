#!/usr/bin/python3
"""Reserve as the regular user. Only the interactive operator can invoke sudo."""
import argparse
import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import pwd
import re
import secrets
import shutil
import signal
import subprocess as sp
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
OUT = ROOT / 'artifacts/gpu/hybrid'
HOOK = ROOT / 'src/hooks/cgroups/pbs_cgroups_v2.PY'
HELPER = HERE / 'privileged.py'
DIGEST = '5ecdb2ecaa165f7a4ccdb9440313c704c10418611a24078fb5185b9c77d2cb79'
PBS = '/opt/pbs/bin/'
HOST = os.uname().nodename.split('.')[0]
ACCOUNT = pwd.getpwuid(os.getuid())
ENV = {'PATH': PBS + ':/usr/bin:/usr/sbin:/bin', 'HOME': ACCOUNT.pw_dir,
       'USER': ACCOUNT.pw_name, 'LOGNAME': ACCOUNT.pw_name, 'LC_ALL': 'C'}
WARNING = ('First cgroup2 mount may add 0::/ to /proc/PID/cgroup host-wide until reboot. '
           'Do not proceed if that change is unacceptable.')


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def pbs(tool, *args, **kwargs):
    return sp.check_output([PBS + tool] + list(args), universal_newlines=True,
                           timeout=25, env=ENV, **kwargs).strip()


def reservation(rid, state=None):
    data = pbs('pbs_rstat', '-f', rid)
    if state:
        require('reserve_state = ' + state in data, 'Reservation is not running')
    require('resv_nodes = (' + HOST + ':' in data and 'Resource_List.ngpus = 2' in data,
            'Unexpected reservation placement')
    return data


def status(job):
    return json.loads(pbs('qstat', '-xf', '-F', 'json', job))['Jobs'][job]


def membership():
    return [r for r in Path('/proc/1/cgroup').read_text().splitlines()
            if not r.startswith('0::')]


def unmounted():
    return ' - cgroup2 ' not in Path('/proc/self/mountinfo').read_text()


def validate(record):
    job, rid, nonce = record['job'], record['rid'], record['nonce']
    require(re.fullmatch(r'R[0-9]+\.[A-Za-z0-9_.-]+', rid)
            and re.fullmatch(r'[0-9]+\.[A-Za-z0-9_.-]+', job)
            and re.fullmatch('[0-9a-f]{32}', nonce), 'Invalid ticket')
    reservation(rid, 'RESV_RUNNING')
    row = status(job)
    require(row['Job_Owner'].split('@')[0] == ENV['USER'] and row['job_state'] == 'R'
            and row['queue'] == rid.split('.')[0] and row['exec_vnode'].startswith('(' + HOST + ':')
            and int(row['Resource_List']['ngpus']) == 2, 'Expected own dual-GPU reservation job')
    require(unmounted(), 'Unexpected v2 mount')
    return job, nonce


def operate(path):
    # The helper and the pinned hook travel on stdin. NFS root squash is fine.
    record = json.loads((path / 'ticket.json').read_text())
    job, nonce = validate(record)
    source = HELPER.read_bytes()
    require(hashlib.sha256(source).hexdigest() == DIGEST, 'Unexpected helper digest')
    bootstrap = ("import hashlib,sys; b=sys.stdin.buffer.read(%d); "
                 "hashlib.sha256(b).hexdigest()=='%s' or sys.exit('Bad helper digest'); "
                 "exec(compile(b,'privileged.py','exec'))") % (len(source), DIGEST)
    result = sp.run(['/usr/bin/sudo', '--', '/usr/bin/python3', '-ISB', '-c', bootstrap,
                     job, nonce, 'live', HOST], input=source + HOOK.read_bytes(),
                    stdout=sp.PIPE, cwd='/')
    print(result.stdout.decode(), end='', flush=True)
    require(result.returncode == 0 and b'PASS private v2 leaves removed' in result.stdout,
            'Helper did not confirm cleanup. Check operator output.')
    (path / 'helper.log').write_bytes(result.stdout)


def preflight():
    require(unmounted(), 'Expected an unmounted v2 hierarchy')
    node = pbs('pbsnodes', '-v', HOST)
    require('state = free' in node and 'resources_available.ngpus = 2' in node
            and 'resources_assigned.ncpus = 0' in node
            and not re.search(r'resources_assigned.ngpus = [1-9]|\s(?:jobs|resv) = ', node),
            'Node busy or already reserved')
    info = sp.check_output(['/usr/bin/nvidia-smi', '--query-gpu=name,memory.used',
                            '--format=csv,noheader,nounits'], timeout=12, universal_newlines=True)
    require(info.strip().splitlines() == ['NVIDIA L40, 0'] * 2, 'Expected two idle L40s')


def controller(manual):
    preflight()
    path = Path(tempfile.mkdtemp(prefix='test-', dir=str(OUT)))
    print('Evidence', path, flush=True)
    before = membership()
    nonce = secrets.token_hex(16)
    rid = job = None
    pointer = OUT / 'active'
    try:
        start = datetime.datetime.now() + datetime.timedelta(seconds=100)
        selection = 'select=1:host=' + HOST + ':ncpus=4:mem=8gb:ngpus=2'
        response = pbs('pbs_rsub', '-R', start.strftime('%Y%m%d%H%M'), '-D', '00:08:00',
                       '-N', 'L40hybrid', '-m', 'n', '-l', selection, '-l', 'place=shared')
        print(response, flush=True)
        candidate = response.split()[0]
        require(re.fullmatch(r'R[0-9]+\.[A-Za-z0-9_.-]+', candidate), 'Invalid reservation ID')
        rid = candidate
        (path / 'reservation').write_text(rid)
        for _ in range(15):
            if 'RESV_CONFIRMED' in pbs('pbs_rstat', '-f', rid):
                break
            time.sleep(1)
        reservation(rid, 'RESV_CONFIRMED')
        queue = rid.split('.')[0]
        shutil.copyfile(str(HERE / 'probe.py'), str(path / 'probe.py'))
        script = ('#!/bin/bash\nset -eu\numask 077\ncd "$TESTDIR"\n'
                  'exec /usr/bin/python3 -ISB probe.py run "$TOKEN" live >probe.log 2>&1\n')
        candidate = pbs('qsub', '-q', queue, '-N', 'L40hybrid', '-m', 'n', '-r', 'n',
                        '-o', str(path / 'stdout'), '-e', str(path / 'stderr'),
                        '-l', selection, '-l', 'walltime=00:06:00',
                        '-v', 'TESTDIR=%s,TOKEN=%s,TEST_HOST=%s' % (path, nonce, HOST),
                        input=script, cwd=str(path))
        require(re.fullmatch(r'[0-9]+\.[A-Za-z0-9_.-]+', candidate), 'Invalid job ID')
        job = candidate
        record = dict(job=job, rid=rid, nonce=nonce)
        (path / 'ticket.json').write_text(json.dumps(record))
        print('Job', job, 'waiting for scheduled baseline', flush=True)
        for _ in range(65):
            if (path / 'ready').exists():
                break
            require(status(job)['job_state'] in ('Q', 'R', 'W'), 'Job stopped before baseline')
            time.sleep(3)
        require((path / 'ready').exists(), 'Baseline timed out')
        validate(record)
        pointer.write_text(path.name)
        print('BASELINE OK. Waiting for the operator helper.', flush=True)
        if manual:
            operate(path)
        for _ in range(100):
            row = status(job)
            if row['job_state'] == 'F':
                break
            time.sleep(3)
        report = (path / 'probe.log').read_text()
        print(report, flush=True)
        require(row['job_state'] == 'F' and int(row['Exit_status']) == 0 and
                'PASS hybrid matrix physical L40' in report, 'Hardware matrix incomplete')
        for _ in range(15):
            if (path / 'helper.log').exists():
                break
            time.sleep(1)
        require((path / 'helper.log').is_file(), 'Missing helper cleanup evidence')
    finally:
        for sig in (signal.SIGHUP, signal.SIGTERM, signal.SIGINT):
            signal.signal(sig, signal.SIG_IGN)
        if pointer.is_file() and pointer.read_text() == path.name:
            pointer.unlink()
        if job:
            try:
                if status(job)['job_state'] not in ('F', 'E'):
                    pbs('qdel', job)
            except (sp.SubprocessError, KeyError) as error:
                print('Check job cleanup', job, error, file=sys.stderr)
        if rid:
            # Only retire the reservation we just created. Never remove other jobs.
            remaining = pbs('qselect', '-q', rid.split('.')[0]).split()
            require(all(j == job for j in remaining), 'Unexpected reservation job, will expire')
            pbs('pbs_rdel', rid)
            (path / 'released').write_text(str(datetime.datetime.utcnow()) + ' UTC')
            print('Released', rid, flush=True)
        if job:
            leaf = Path('/sys/fs/cgroup/devices/pbs_jobs.service/jobid') / job
            for _ in range(30):
                if not leaf.exists():
                    break
                time.sleep(1)
            require(not leaf.exists(), 'v1 leaf still present')
        require(membership() == before and unmounted(), 'Host membership or mount changed')
        print('Host v1 membership unchanged, no host cgroup2 mount. v2 line visible:',
              '0::/' in Path('/proc/1/cgroup').read_text().splitlines(), flush=True)
    (path / 'PASS').write_text('verified\n')
    print('PASS confirmed physical hybrid test and cleanup', flush=True)


def interrupted(*args):
    raise RuntimeError('Test interrupted')


def main():
    parser = argparse.ArgumentParser(description=WARNING)
    parser.add_argument('--node', required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--stage', action='store_true', help='Reserve and wait without sudo')
    mode.add_argument('--accept-v2-visibility', action='store_true', help='Operator action only')
    args = parser.parse_args()
    require(os.getuid() != 0 and HOST == args.node and re.fullmatch('[A-Za-z0-9_-]+', HOST),
            'Use your normal account on the intended execution node')
    require(not os.getenv('PBS_JOBID') and re.fullmatch('[A-Za-z0-9_./-]+', str(ROOT)),
            'Run from a login terminal in the checkout')
    os.umask(0o077)
    OUT.mkdir(mode=0o700, parents=True, exist_ok=True)
    require(OUT.stat().st_uid == os.getuid() and not OUT.stat().st_mode & 0o077,
            'Evidence directory must be private')
    for sig in (signal.SIGHUP, signal.SIGTERM):
        signal.signal(sig, interrupted)
    if args.accept_v2_visibility:
        print(WARNING, flush=True)
        require(sys.stdin.isatty(), 'Interactive operator terminal required')
        sp.check_call(['/usr/bin/sudo', '-v'])
    with (OUT / 'controller.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            require(args.accept_v2_visibility, 'Reservation controller already active')
            print('Waiting for the existing PBS controller and dual-card baseline.', flush=True)
            for _ in range(100):
                if (OUT / 'active').is_file():
                    name = (OUT / 'active').read_text()
                    require(re.fullmatch('test-[a-z0-9_]+', name), 'Invalid run directory')
                    operate(OUT / name)
                    return
                time.sleep(2)
            raise RuntimeError('No active job. Check the previous test before retrying.')
        require(not (OUT / 'active').exists(), 'Inspect the stale ticket before retrying')
        controller(args.accept_v2_visibility)


if __name__ == '__main__':
    main()
