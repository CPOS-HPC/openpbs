"""Stage two independent single-GPU jobs or operate an existing staged run."""
import argparse
import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import secrets
import shutil
import signal
import subprocess as sp
import sys
import tempfile
import time
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
base = runpy.run_path(str(HERE / 'run.py'))
HOST, OUT = base['HOST'], base['OUT']
require, pbs, status = base['require'], base['pbs'], base['status']
MANAGER = 'b782c15de4bc0159327897c9f23340da0e9de63598da882e0896476c160c3eed'
POINTER = OUT / 'active-life'
V1 = Path('/sys/fs/cgroup/devices/pbs_jobs.service/jobid')


def bootstrap():
    code = "import hashlib,sys\n"
    payload = b''
    for name, path, digest in [('common', base['HELPER'], base['DIGEST']),
                               ('manager', HERE / 'manager.py', MANAGER)]:
        data = path.read_bytes()
        require(hashlib.sha256(data).hexdigest() == digest, 'Unexpected ' + name + ' digest')
        payload += data
        code += ("b=sys.stdin.buffer.read(%d)\n"
                 "hashlib.sha256(b).hexdigest()=='%s' or sys.exit('Bad digest')\n"
                 "%s={'__name__':'%s'}\n" % (len(data), digest, name, name))
        if name == 'manager':
            code += "manager['common']=common\n"
        code += "exec(compile(b,'%s','exec'),%s)\n" % (path.name, name)
    return code, payload + base['HOOK'].read_bytes()


def validate(job, queue, state='R'):
    row = status(job)
    require(row['Job_Owner'].split('@')[0] == base['ENV']['USER']
            and row['job_state'] == state and row['queue'] == queue
            and int(row['Resource_List']['ngpus']) == 1, 'Unexpected PBS job state')
    if state == 'R':
        require(row['exec_vnode'].startswith('(' + HOST + ':')
                and ':ngpus=1' in row['exec_vnode'], 'Wrong job placement')
    return row


def operate():
    require(sys.stdin.isatty(), 'Interactive operator terminal needed')
    require(POINTER.exists(), 'No active two-job baseline. Do not start a second reservation.')
    name = POINTER.read_text()
    require(re.fullmatch('life-[a-z0-9_]+', name), 'Bad path')
    path = OUT / name
    record = json.loads((path / 'ticket.json').read_text())
    rid, jobs, nonce = record['rid'], record['jobs'], record['nonce']
    require(re.fullmatch(r'R[0-9]+\.[A-Za-z0-9_.-]+', rid)
            and re.fullmatch('[0-9a-f]{32}', nonce)
            and set(jobs) == set('ABC') and len(set(jobs.values())) == 3
            and all(re.fullmatch(r'[0-9]+\.[A-Za-z0-9_.-]+', j) for j in jobs.values()),
            'Invalid ticket')
    code, payload = bootstrap()
    print(base['WARNING'], flush=True)
    sp.check_call(['/usr/bin/sudo', '-v'])
    base['reservation'](rid, 'RESV_RUNNING')
    for tag, job in jobs.items():
        validate(job, rid.split('.')[0], 'H' if tag == 'C' else 'R')
    require(base['unmounted']() and POINTER.read_text() == name
            and not (path / 'stop').exists(), 'Controller stopped or v2 is mounted')
    args = ['/usr/bin/sudo', '--', '/usr/bin/python3', '-ISB', '-c', code,
            'live', HOST, nonce] + [jobs[x] for x in 'ABC']
    with (path / 'helper.log').open('xb') as log:
        result = sp.run(args, cwd='/', input=payload, stdout=log)
    report = (path / 'helper.log').read_text()
    print(report, flush=True)
    require(result.returncode == 0 and 'PASS lifecycle cleanup' in report,
            'Helper failed. Check output and controller cleanup.')
    (path / 'operator.done').touch()


def ticks(path, tag):
    f = path / (tag + '.ticks')
    if not f.exists():
        return []
    return [line.split() for line in f.read_text().splitlines(keepends=True)
            if line.endswith('\n')]


def wait(path, fn, label, seconds=70):
    until = time.monotonic() + seconds
    while not fn():
        require(time.monotonic() < until, 'Timeout waiting for ' + label)
        require(not (path / 'stop').exists(), 'Stopped')
        time.sleep(0.25)


def logged(path, text):
    log = path / 'helper.log'
    return log.exists() and text in log.read_text()


def baseline(path, tag, timeout=75):
    f = path / (tag + '.ready')
    wait(path, lambda: f.exists() and f.read_text() in ('0', '1'), tag + ' baseline', timeout)
    return int(f.read_text())


def ready(path, tag):
    (path / (tag + '.go')).touch(exist_ok=False)
    wait(path, lambda: len(ticks(path, tag)) >= 5, tag + ' live context')
    print('LIVE', tag, flush=True)


def matrix(path, action):
    minors = {tag: baseline(path, tag) for tag in 'AB'}
    require(set(minors.values()) == {0, 1}, 'v1 did not assign distinct devices')
    wait(path, lambda: logged(path, 'READY '), 'manual helper', 260)
    for tag in sorted('AB', key=minors.get):
        ready(path, tag)
    history = []

    def checkpoint(label):
        previous = len(ticks(path, 'B'))
        wait(path, lambda: len(ticks(path, 'B')) >= previous + 4, 'B progress', 10)
        _, pid, value = ticks(path, 'B')[-1]
        history.append((label, pid, int(value)))
        print('B continuous', label, pid, value, flush=True)

    checkpoint('parallel')
    (path / 'rerun').touch()
    action('rerun')
    wait(path, lambda: logged(path, 'REMOVED A '), 'old A removal')
    require(baseline(path, 'A2') == minors['A'], 'Rerun got wrong card')
    ready(path, 'A2')
    action('restarted')
    checkpoint('rerun')
    action('delete')
    wait(path, lambda: logged(path, 'REMOVED A2 '), 'rerun removal')
    checkpoint('deleted')
    action('reuse')
    require(baseline(path, 'C') == minors['A'], 'Wrong recycled card')
    ready(path, 'C')
    checkpoint('reused')
    (path / 'C.fail').touch()
    wait(path, lambda: logged(path, 'REMOVED C '), 'abnormal exit cleanup')
    action('failed')
    checkpoint('abnormal')
    (path / 'B.end').touch()
    wait(path, lambda: logged(path, 'PASS lifecycle cleanup'), 'manager cleanup')
    action('normal')
    for tag in ['A', 'A2', 'C', 'B']:
        rows = ticks(path, tag)
        require(len({row[1] for row in rows}) == 1 and
                all(int(row[2]) == 42 + i for i, row in enumerate(rows)), 'Broken heartbeat')
    b = ticks(path, 'B')
    for tag in ('A', 'A2', 'C'):
        rows = ticks(path, tag)
        overlap = min(float(b[-1][0]), float(rows[-1][0])) - max(float(b[0][0]), float(rows[0][0]))
        require(overlap > 0.5, 'Insufficient context overlap')
        print('PASS overlap B', tag, round(overlap, 3), flush=True)
    (path / 'history.json').write_text(json.dumps(history, indent=2))


def run_jobs(path, rid, jobs):
    queue = rid.split('.')[0]
    token = secrets.token_hex(16)
    for f in ['jobs.py', 'probe.py']:
        shutil.copyfile(str(HERE / f), str(path / f))
    xml = ET.fromstring(sp.check_output(['/usr/bin/nvidia-smi', '-q', '-x'], timeout=10))
    ids = {int(g.findtext('minor_number')): g.findtext('uuid') for g in xml.findall('gpu')}
    require(set(ids) == {0, 1} and len(set(ids.values())) == 2, 'Unexpected cards')
    (path / 'cards.json').write_text(json.dumps([ids[0], ids[1]]))
    script = ('#!/bin/bash\nset -eu\numask 077\ncd "$TESTDIR"\n'
              'exec /usr/bin/python3 -ISBu jobs.py run >>"$LABEL.log" 2>&1\n')
    for tag in 'ABC':
        args = ['-h'] if tag == 'C' else []
        job = pbs('qsub', *args, '-q', queue, '-N', 'Life' + tag, '-m', 'n',
                  '-r', 'y' if tag == 'A' else 'n',
                  '-o', str(path / (tag + '.out')), '-e', str(path / (tag + '.err')),
                  '-l', 'select=1:host=' + HOST + ':ncpus=2:mem=4gb:ngpus=1',
                  '-l', 'walltime=' + ('00:03:00' if tag == 'C' else '00:07:00'), '-v',
                  'LABEL=%s,MODE=live,TESTDIR=%s,TOKEN=%s,TEST_HOST=%s' % (tag, path, token, HOST),
                  input=script, cwd=str(path))
        require(re.fullmatch(r'[0-9]+\.[A-Za-z0-9_.-]+', job), 'Invalid job id')
        jobs[tag] = job
        print(tag, job, flush=True)
    (path / 'ticket.json').write_text(json.dumps(dict(jobs=jobs, rid=rid, nonce=token)))
    require({baseline(path, tag, 150) for tag in 'AB'} == {0, 1}, 'Expected distinct GPUs')
    base['reservation'](rid, 'RESV_RUNNING')
    validate(jobs['C'], queue, 'H')

    def record(tag, phase, state='R', attempts=1, result=None):
        row = validate(jobs[tag], queue, state)
        # The server can mark the job R before the MoM reports its session.
        if state == 'R':
            deadline = time.monotonic() + 40
            while not row.get('session_id') or (attempts == 2 and row['session_id'] == a):
                require(time.monotonic() < deadline, 'Missing new PBS session')
                time.sleep(1)
                row = validate(jobs[tag], queue, state)
        fields = ['job_state', 'session_id', 'exec_vnode', 'run_count', 'Exit_status']
        data = {k: row.get(k) for k in fields}
        (path / (tag + '.' + phase + '.json')).write_text(json.dumps(data))
        require(int(data['run_count']) == attempts, 'Wrong PBS attempt')
        if result is not None:
            require(int(data['Exit_status']) == result, 'Wrong exit status')
        return data['session_id']

    a = record('A', 'initial')
    b = record('B', 'initial')
    require(a and b and a != b, 'Expected distinct PBS sessions')
    POINTER.write_text(path.name)
    print('BASELINE OK. Run the manual operator now.', flush=True)

    def action(step):
        require(record('B', step, 'F' if step == 'normal' else 'R',
                       result=0 if step == 'normal' else None) == b, 'B restarted')
        if step == 'rerun':
            require(record('A', 'live') == a, 'A restarted early')
            pbs('qrerun', jobs['A'])
        elif step == 'restarted':
            require(record('A', step, attempts=2) != a, 'A session unchanged')
        elif step == 'delete':
            validate(jobs['A'], queue)
            pbs('qdel', jobs['A'])
        elif step == 'reuse':
            finished('A')
            record('A', 'deleted', 'F', 2, 271)
            validate(jobs['C'], queue, 'H')
            pbs('qrls', jobs['C'])
        elif step == 'failed':
            finished('C')
            record('C', 'failed', 'F', 1, 33)

    def finished(tag):
        wait(path, lambda: status(jobs[tag])['job_state'] == 'F' and
             not (V1 / jobs[tag]).exists(), tag + ' PBS cleanup', 50)

    def transition(step):
        if step == 'normal':
            finished('B')
        action(step)

    matrix(path, transition)
    wait(path, lambda: (path / 'operator.done').exists(), 'operator success', 15)


def stage():
    base['preflight']()
    bootstrap()
    require(not POINTER.exists() and not (OUT / 'active').exists(), 'Existing staged run')
    before = base['membership']()
    path = Path(tempfile.mkdtemp(prefix='life-', dir=str(OUT)))
    print('Evidence', path, flush=True)
    jobs, rid = {}, None
    try:
        start = datetime.datetime.now() + datetime.timedelta(seconds=105)
        response = pbs('pbs_rsub', '-R', start.strftime('%Y%m%d%H%M'), '-D', '00:12:00',
                       '-N', 'L40life', '-m', 'n', '-l', 'select=1:host=' + HOST +
                       ':ncpus=4:mem=8gb:ngpus=2', '-l', 'place=shared')
        candidate = response.split()[0]
        require(re.fullmatch(r'R[0-9]+\.[A-Za-z0-9_.-]+', candidate), 'Invalid reservation')
        rid = candidate
        print(response, flush=True)
        (path / 'reservation').write_text(rid)
        wait(path, lambda: 'RESV_CONFIRMED' in pbs('pbs_rstat', '-f', rid), 'confirmation', 20)
        base['reservation'](rid, 'RESV_CONFIRMED')
        run_jobs(path, rid, jobs)
    finally:
        for sig in (signal.SIGHUP, signal.SIGTERM, signal.SIGINT):
            signal.signal(sig, signal.SIG_IGN)
        (path / 'stop').touch()
        if POINTER.is_file() and POINTER.read_text() == path.name:
            POINTER.unlink()
        # Give stopped probes time to enter E before requesting deletion.
        if jobs:
            time.sleep(2)
        for job in jobs.values():
            try:
                if status(job)['job_state'] not in ('F', 'E'):
                    pbs('qdel', job)
            except (sp.SubprocessError, KeyError) as error:
                print('Check cleanup', job, error, flush=True)
        if rid:
            remaining = pbs('qselect', '-q', rid.split('.')[0]).split()
            require(set(remaining) <= set(jobs.values()), 'Unexpected job. Allow expiry.')
            pbs('pbs_rdel', rid)
            deadline = time.monotonic() + 55
            while (any((V1 / j).exists() for j in jobs.values()) or
                   rid in pbs('pbsnodes', '-v', HOST)):
                require(time.monotonic() < deadline, 'PBS cleanup pending')
                time.sleep(2)
            (path / 'released').write_text(str(datetime.datetime.utcnow()) + ' UTC')
            print('Released', rid, flush=True)
        require(base['unmounted']() and base['membership']() == before
                and all(not (V1 / j).exists() for j in jobs.values()), 'Check host cleanup')
    (path / 'PASS').write_text('verified\n')
    print('PASS physical lifecycle and cleanup', flush=True)


def main():
    parser = argparse.ArgumentParser(description=base['WARNING'])
    parser.add_argument('--node', required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--stage', action='store_true')
    mode.add_argument('--operate', action='store_true')
    args = parser.parse_args()
    require(os.getuid() != 0 and not os.getenv('PBS_JOBID') and HOST == args.node
            and re.fullmatch('[A-Za-z0-9_-]+', HOST)
            and re.fullmatch('[A-Za-z0-9_./-]+', str(OUT)), 'Use a normal login on the node')
    os.umask(0o077)
    OUT.mkdir(mode=0o700, parents=True, exist_ok=True)
    require(OUT.stat().st_uid == os.getuid() and not OUT.stat().st_mode & 0o077,
            'Expected private evidence directory')
    if args.operate:
        operate()
        return
    for sig in (signal.SIGHUP, signal.SIGTERM):
        signal.signal(sig, base['interrupted'])
    with (OUT / 'controller.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        stage()


if __name__ == '__main__':
    main()
