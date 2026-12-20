#!/usr/bin/env python3
"""Real MoM, scheduler, controller and job-owner checks on a disposable guest."""
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import time

BASE = Path('/sys/fs/cgroup/system.slice/pbsjobsv2.service')
BIN = '/opt/pbs/bin/'
HOME = Path('/home/labjob')
ACTIVE = set()


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def output(*args, **kwargs):
    return sp.check_output(args, universal_newlines=True, timeout=60, **kwargs).strip()


def submit(body, select='select=1:ncpus=1:mem=64mb'):
    job = output('runuser', '-u', 'labjob', '--', BIN + 'qsub', '-q', 'lab', '-k', 'oe',
                 '-r', 'y', '-l', select, '-l', 'walltime=00:10:00', '-N', 'v2lab',
                 input='#!/bin/bash\nset -eu\n' + body + '\n', cwd=str(HOME))
    ACTIVE.add(job)
    return job


def wait(job, state, attempt=None):
    for _ in range(90):
        data = json.loads(output(BIN + 'qstat', '-xf', '-F', 'json', job))['Jobs'][job]
        if (data['job_state'] == state and (state != 'R' or data.get('session_id'))
                and (attempt is None or int(data.get('run_count', 0)) == attempt)):
            return data
        time.sleep(1)
    raise RuntimeError('Expected %s, observed %s' % (state, data['job_state']))


def cleaned(job):
    for _ in range(40):
        if not (BASE / ('job-' + job)).exists():
            ACTIVE.discard(job)
            return
        time.sleep(1)
    raise RuntimeError('Stale cgroup')


def live(job, attempt=1):
    path = BASE / ('job-' + job)
    # The server can report the new run_count with the previous session
    # until the MoM's next status update. Require actual kernel membership.
    for _ in range(60):
        row = wait(job, 'R', attempt)
        sid = int(row['session_id'])
        if path.exists() and str(sid) in (path / 'cgroup.procs').read_text().split():
            break
        time.sleep(1)
    else:
        raise RuntimeError('No matching live job session in leaf')
    require(sid > 1, 'No job session')
    cpus = (path / 'cpuset.cpus.effective').read_text().strip()
    require(cpus.isdigit() and (path / 'cpu.max').read_text().strip() == '100000 100000',
            'Expected one CPU and one CPU period')
    require(int((path / 'memory.max').read_text()) == 67108864
            and int((path / 'memory.swap.max').read_text()) == 0, 'Incorrect memory limits')
    require(os.sched_getaffinity(sid) == {int(cpus)}, 'Unexpected job affinity')
    require(str(sid) in (path / 'cgroup.procs').read_text().split(), 'Session outside leaf')
    return sid, cpus


def check_guest(v2=True):
    require(os.geteuid() == 0 and Path('/run/openpbs-disposable-vm').is_file()
            and output('systemd-detect-virt', '--vm') in ('qemu', 'kvm')
            and output('hostname', '-s') == 'pbs-lab' and os.listdir('/sys/class/net') == ['lo']
            and len(Path('/proc/swaps').read_text().splitlines()) == 1
            and not any(os.getenv(k) for k in ('PBS_DEFAULT', 'PBS_CONF_FILE', 'PBS_SERVER'))
            and 'PBS_SERVER=pbs-lab' in Path('/etc/pbs.conf').read_text().splitlines()
            and (not v2 or BASE.is_dir()) and not output(BIN + 'qselect'), 'Requires an idle isolated guest')
    active, inactive = ('pbs_cgroups_v2', 'pbs_cgroups')
    if not v2:
        active, inactive = inactive, active
    require('enabled = true' in output(BIN + 'qmgr', '-c', 'list hook ' + active)
            and 'enabled = false' in output(BIN + 'qmgr', '-c', 'list hook ' + inactive),
            'Enable only ' + active)


def restart():
    job = submit('exec sleep 480')
    before = live(job)
    mom = output('pgrep', '-xo', 'pbs_mom')
    require(output(BIN + 'qselect') == job, 'Unrelated work arrived')
    output(BIN + 'qterm', '-t', 'quick')
    for _ in range(120):
        if sp.call(['pgrep', '-x', 'pbs_server.bin'], stdout=sp.DEVNULL) == 1:
            break
        time.sleep(1)
    else:
        raise RuntimeError('Server failed to stop')
    if sp.call(['systemd-detect-virt', '--chroot']) == 0:
        # The EL8 payload in the newer guests uses a private, labeled PG log.
        if sp.call(['pgrep', '-x', 'postgres'], stdout=sp.DEVNULL) == 1:
            sp.check_call(['runuser', '-u', 'postgres', '--', '/usr/bin/pg_ctl',
                           '-D', '/var/spool/pbs/datastore', '-o', '-p 15007',
                           '-l', '/var/lib/pgsql/v2-test.log', '-w', 'start'], cwd='/tmp', timeout=90)
        sp.check_call(['/opt/pbs/libexec/pbs_init.d', 'start'], timeout=180)
    else:
        # Use the guest service manager's SELinux context. Restarting the
        # whole pbs.service would also stop the MoM under test.
        sp.check_call(['systemd-run', '--property=RemainAfterExit=yes',
                       '/opt/pbs/libexec/pbs_init.d', 'start'], timeout=30)
    for _ in range(90):
        if sp.call([BIN + 'qstat', '-B'], stdout=sp.DEVNULL, stderr=sp.DEVNULL,
                   timeout=10) == 0:
            break
        time.sleep(1)
    else:
        raise RuntimeError('Server did not become ready')
    require(output('pgrep', '-xo', 'pbs_mom') == mom and live(job) == before,
            'MoM, session or CPU changed')
    output(BIN + 'qdel', job)
    wait(job, 'F')
    cleaned(job)
    print('PASS server restart, same MoM, session, attempt, CPU and limits', flush=True)


def jobs():
    left, right = submit('exec sleep 480'), submit('exec sleep 480')
    first, other = live(left), live(right)
    require(first[1] != other[1], 'Overlapping cpusets')
    print('PASS concurrent jobs, disjoint CPU sets, quotas, memory and swap', flush=True)
    output(BIN + 'qrerun', left)
    retry = live(left, 2)
    require(first[0] != retry[0] and retry[1] != other[1] and live(right) == other,
            'Unexpected rerun session or changed neighbor')
    print('PASS rerun, attempt count and unaffected neighbor', flush=True)
    for job in (left, right):
        output(BIN + 'qdel', job)
        wait(job, 'F')
        cleaned(job)
    print('PASS deletion and cleanup', flush=True)
    for size in (16, 128, 16):
        job = submit("exec python3 -c 'a = bytearray(%d * 1024 * 1024)'" % size)
        code = int(wait(job, 'F')['Exit_status'])
        cleaned(job)
        found = any(';' + job + ';cgroup v2 memory limit exceeded (oom_kill)' in
                    path.read_text(errors='replace') for path in Path('/var/spool/pbs/mom_logs').glob('[0-9]*'))
        print('memory MiB', size, 'exit', code, 'oom_kill', found, flush=True)
        require((code == 137 and found) if size > 64 else (code == 0 and not found),
                'Unexpected memory enforcement')
    job = submit('exit 91', 'select=1:ncpus=1')
    require('s' in wait(job, 'H')['Hold_Types'], 'Missing system hold on incomplete request')
    output(BIN + 'qdel', job)
    cleaned(job)
    require(not list(BASE.glob('job-*')), 'Leftover job leaves')
    print('PASS incomplete request held, no leftover groups', flush=True)


if __name__ == '__main__':
    check_guest()
    try:
        if sys.argv[1:] == ['--restart']:
            restart()
        elif not sys.argv[1:]:
            jobs()
        else:
            raise SystemExit('Expected no arguments or --restart')
    finally:
        for active in ACTIVE:
            sp.call([BIN + 'qdel', active], timeout=30)
