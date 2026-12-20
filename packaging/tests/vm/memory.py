#!/usr/bin/env python3
"""Exercise configured memory headroom, hard limits and cleanup in the lab."""
import os
from pathlib import Path
import re
import subprocess as sp
import time

from ptl.lib.pbs_testlib import JOB, NODE, PTL_CLI, Server
from recovery import output, require


def submit(mib):
    body = """#!/bin/bash
set -eu
cg=$(awk -F: '$2=="memory" {print $3}' /proc/self/cgroup)
[[ $cg == */"$PBS_JOBID" ]] || exit 90
limit=$(cat "/sys/fs/cgroup/memory$cg/memory.limit_in_bytes")
[[ $limit == 67108864 ]] || exit 91
exec python3 -c 'import time; a=bytearray(%d*1024*1024); time.sleep(2)'
""" % mib
    return sp.check_output(['runuser', '-u', 'labjob', '--', '/opt/pbs/bin/qsub',
                            '-q', 'lab', '-k', 'oe', '-l', 'select=1:ncpus=1:mem=64mb',
                            '-N', 'memtest'], input=body, universal_newlines=True,
                           cwd='/home/labjob').strip()


def check():
    require(os.geteuid() == 0 and Path('/run/openpbs-disposable-vm').is_file()
            and output('systemd-detect-virt', '--vm') in ('qemu', 'kvm')
            and output('hostname', '-s') == 'pbs-lab' and os.listdir('/sys/class/net') == ['lo']
            and len(Path('/proc/swaps').read_text().splitlines()) == 1,
            'Requires a swap-free isolated test VM')
    server = Server('pbs-lab', stat=False)
    server.set_op_mode(PTL_CLI)
    server.expect(NODE, {'state': 'free'}, id='pbs-lab', max_attempts=45, interval=2)
    node, = server.status(NODE, id='pbs-lab')
    total = int(re.search(r'MemTotal:\s+(\d+)', Path('/proc/meminfo').read_text())[1])
    parent = Path('/sys/fs/cgroup/memory/pbs_jobs.service/jobid/memory.limit_in_bytes')
    require(int(parent.read_text()) == total * 1024 - 512 * 1024**2, 'Wrong cgroup headroom')
    # The unmodified hook also hides 1 MiB from the scheduler for MemTotal jitter.
    expected = total // 1024 - 512 - 1
    require(node['resources_available.mem'] == '%dmb' % expected, 'Unexpected memory reserve')
    print('PASS memory reserve 512 MiB, available', expected, flush=True)
    for mib in (16, 128, 16):
        job = submit(mib)
        print('Testing', job, mib, flush=True)
        server.expect(JOB, {'job_state': 'F'}, id=job, extend='x', max_attempts=60, interval=2)
        row, = server.status(JOB, id=job, extend='x')
        code = int(row['Exit_status'])
        logs = Path('/var/spool/pbs/mom_logs')
        reported = any(';' + job + ';Cgroup memory limit exceeded' in p.read_text(errors='replace')
                       for p in logs.glob('[0-9]*'))
        print('exit', code, 'memory event', reported, flush=True)
        if mib < 64:
            require(code == 0 and not reported, 'Unexpected failure within limit')
        else:
            require(code not in (0, 90, 91) and reported, 'Missing memory enforcement evidence')
        for _ in range(30):
            if all(not list(Path('/sys/fs/cgroup', key).rglob(job)) for key in ('memory', 'devices')):
                break
            time.sleep(1)
        else:
            raise SystemExit('Stale job cgroup')
    print('PASS memory limits and cleanup')


if __name__ == '__main__':
    check()
