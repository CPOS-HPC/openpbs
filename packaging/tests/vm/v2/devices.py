#!/usr/bin/env python3
"""Exercise actual BPF device grants in the isolated, GPU-free QEMU lab."""
import json
import os
from pathlib import Path
import time

import jobs as lab

STATE = Path('/run/pbsjobsv2-grants')
ORIGINAL = Path('/root/new.PY')
FIXTURE = Path('/root/serial.PY')
NAMES = ['GPU-00000000-0000-0000-0000-%012d' % i for i in (1, 2)]
DRIVERS = ['/dev/ttyS2', '/dev/ttyS3']
PROBE = """import errno,json,os,time
from pathlib import Path
opened = []
for i in (2,3):
    try:
        fd = os.open('/dev/ttyS%d' % i, os.O_RDWR | os.O_NONBLOCK | os.O_NOCTTY)
    except OSError as exc:
        if exc.errno != errno.EPERM:
            raise
    else:
        opened.append(i)
        os.close(fd)
data = [os.environ['CUDA_VISIBLE_DEVICES'], opened]
Path('/home/labjob/access.' + os.environ['PBS_JOBID'] + '.' + str(os.getsid(0))).write_text(json.dumps(data))
time.sleep(480)
"""


def install(path):
    lab.output(lab.BIN + 'qmgr', '-c',
               'import hook pbs_cgroups_v2 application/x-python default ' + str(path))
    target = Path('/var/spool/pbs/mom_priv/hooks/pbs_cgroups_v2.PY')
    for _ in range(45):
        if target.exists() and target.read_bytes() == path.read_bytes():
            return
        time.sleep(1)
    raise RuntimeError('Hook synchronization failed')


def launch(count):
    return lab.submit("exec python3 - <<'PYJOB'\n" + PROBE + "PYJOB",
                      'select=1:ncpus=1:mem=64mb:ngpus=%d' % count)


def check(job, count, attempt=1):
    sid, cpu = lab.live(job, attempt)
    path = lab.HOME / ('access.%s.%s' % (job, sid))
    for _ in range(45):
        if path.exists() and path.stat().st_size:
            break
        time.sleep(1)
    visible, opened = json.loads(path.read_text())
    record = json.loads((STATE / ('job-' + job)).read_text())
    names = record['uuids']
    lab.require(len(set(names)) == count and len(names) == count and record['program'] > 0
                and visible == ','.join(names)
                and sorted(2 + NAMES.index(uid) for uid in names) == opened, 'Access mismatch')
    return sid, cpu, opened, record['program']


def finish(job):
    lab.output(lab.BIN + 'qdel', job)
    lab.wait(job, 'F')
    lab.cleaned(job)
    lab.require(not (STATE / ('job-' + job)).exists(), 'Grant left behind')


def run():
    lab.check_guest()
    lab.require(not list(Path('/dev').glob('nvidia*')) and not list(lab.BASE.glob('job-*'))
                and not Path('/etc/pbs-cgroups-v2-gpus.json').exists()
                and lab.output('getenforce') == 'Enforcing', 'Expected a GPU-free disposable VM')
    # QEMU must be started with two extra -serial null backends after ttyS1.
    for i, path in enumerate(DRIVERS):
        lab.require(os.stat(path).st_rdev == os.makedev(4, 66+i), 'Wrong serial device')
        os.chmod(path, 0o666)
        lab.output('runuser', '-u', 'labjob', '--', 'python3', '-c',
                   'import os;os.close(os.open("%s",os.O_RDWR|os.O_NOCTTY|os.O_NONBLOCK))' % path)
    source = ORIGINAL.read_text()
    marker = "if __name__ in ('builtins', '__builtin__'):"
    lab.require(source.count(marker) == 1, 'Missing hook entry point')
    fixture = {'cards': {NAMES[0]: [4, 66], NAMES[1]: [4, 67]}, 'shared': []}
    FIXTURE.write_text(source.replace(marker, 'def gpu_inventory():\n    return %r\n\n' % fixture + marker))
    install(ORIGINAL)
    job = launch(1)
    lab.require('s' in lab.wait(job, 'H')['Hold_Types'], 'Missing hold with GPU mode disabled')
    diagnosis = ';' + job + ';pbs_cgroups_v2 event 64: GPU or MIC mode is disabled'
    logs = Path('/var/spool/pbs/mom_logs')
    lab.require(any(diagnosis in log.read_text(errors='replace') for log in logs.glob('[0-9]*')),
                'GPU job held for an unexpected reason')
    finish(job)
    print('PASS GPU request held without opt-in', flush=True)
    install(FIXTURE)
    for count in (0, 2):
        job = launch(count)
        print('PASS count', count, check(job, count), flush=True)
        finish(job)
    left, right = launch(1), launch(1)
    before, neighbor = check(left, 1), check(right, 1)
    lab.require(before[2] != neighbor[2], 'Overlapping grants')
    lab.output(lab.BIN + 'qrerun', left)
    retry = check(left, 1, 2)
    lab.require(retry[0] != before[0] and retry[3] != before[3] and retry[2] == before[2]
                and check(right, 1) == neighbor, 'Rerun corrupted isolation')
    print('PASS concurrent, rerun and neighbor', before, neighbor, retry, flush=True)
    finish(left)
    finish(right)
    lab.require(not list(STATE.iterdir()) and not list(lab.BASE.glob('job-*')), 'Stale grant')
    print('PASS device cleanup', flush=True)


if __name__ == '__main__':
    try:
        run()
    finally:
        for job in list(lab.ACTIVE):
            finish(job)
        if FIXTURE.exists() and not lab.ACTIVE:
            lab.check_guest()
            install(ORIGINAL)
