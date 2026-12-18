#!/usr/bin/env python3
"""Exercise the extra event handlers on a drained unified QEMU guest only."""
import json
from pathlib import Path
import time

import jobs as lab

HOOK = 'pbs_cgroups_v2'
CONFIG = Path('/var/spool/pbs/mom_priv/hooks/' + HOOK + '.CF')


def install(data):
    path = Path('/root/parity.CF')
    path.write_bytes(data)
    lab.output(lab.BIN + 'qmgr', '-c', 'import hook ' + HOOK +
               ' application/x-config default ' + str(path))
    for _ in range(40):
        if CONFIG.exists() and CONFIG.read_bytes() == data:
            return
        time.sleep(1)
    raise RuntimeError('Configuration did not reach the MoM')


def run():
    lab.check_guest()
    original = CONFIG.read_bytes()
    cfg = json.loads(original)
    cfg.update(job_setup_timeout=5)
    cfg['cgroup']['memory']['default'] = '96MB'
    cfg['cgroup']['cpu']['cfs_quota_fudge_factor'] = 0.8
    cfg['cgroup']['cpuset']['mem_fences'] = True
    description = lab.output(lab.BIN + 'qmgr', '-c', 'list hook ' + HOOK)
    lab.require('freq = 15' in description and 'exechost_periodic' in description,
                'Use a 15-second lab frequency')
    orphan = lab.BASE / 'job-987654321.pbs-lab'
    lab.require(not orphan.exists(), 'Unexpected test orphan')
    try:
        install(json.dumps(cfg).encode())
        body = ("exec python3 -c 'import time; x=bytearray(16*1024*1024); "
                "exec(\"while True: sum(range(30000)); time.sleep(0.015)\")'")
        job = lab.submit(body, 'select=1:ncpus=1')
        row = lab.wait(job, 'R')
        group = lab.BASE / ('job-' + job)
        sid = row['session_id']
        inode = group.stat().st_ino
        lab.require(int((group / 'memory.max').read_text()) == 96 * 1024 ** 2
                    and (group / 'cpu.max').read_text().strip() == '80000 100000'
                    and str(sid) in (group / 'cgroup.procs').read_text().split(),
                    'Policy did not apply')
        print('PASS custom memory default and CPU quota', flush=True)
        member = lab.output('runuser', '-u', 'labjob', '--', lab.BIN + 'pbs_attach',
                            '-j', job, '-s', '/bin/cat', '/proc/self/cgroup', cwd=str(lab.HOME))
        lab.require(member.endswith('pbsjobsv2.service/job-' + job), 'Wrong attached group')
        print('PASS pbs_attach as owner', flush=True)
        lab.output(lab.BIN + 'qsig', '-s', 'suspend', job)
        lab.wait(job, 'S')
        lab.require(group.stat().st_ino == inode, 'Group lost on suspend')
        lab.output(lab.BIN + 'qsig', '-s', 'resume', job)
        lab.require(lab.wait(job, 'R')['session_id'] == sid and group.stat().st_ino == inode,
                    'Session changed during suspend/resume')
        print('PASS suspend/resume keeps group and session', flush=True)
        orphan.mkdir()
        for _ in range(60):
            if not orphan.exists():
                break
            time.sleep(1)
        lab.require(not orphan.exists() and group.stat().st_ino == inode,
                    'Periodic reconciliation failed')
        print('PASS periodic orphan cleanup preserves live job', flush=True)
        lab.output(lab.BIN + 'qdel', job)
        row = lab.wait(job, 'F')
        lab.cleaned(job)
        print('Completed usage', row.get('resources_used'), flush=True)
    finally:
        for job in list(lab.ACTIVE):
            lab.output(lab.BIN + 'qdel', job)
            lab.wait(job, 'F')
            lab.cleaned(job)
        if orphan.exists():
            orphan.rmdir()
        install(original)


if __name__ == '__main__':
    run()
