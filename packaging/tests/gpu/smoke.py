#!/usr/bin/env python3
"""Opt-in PTL smoke test on one dedicated non-MIG NVIDIA test host."""
import json
import os
from pathlib import Path
import re
import shlex
import socket
import subprocess as sp
import time
import xml.etree.ElementTree as ET

from ptl.lib.pbs_testlib import JOB, MATCH_RE, NODE, PTL_CLI, SERVER, Server

HOME = Path('/var/spool/pbs')
BIN = '/opt/pbs/bin/'
DEVICES = Path('/sys/fs/cgroup/devices/pbs_jobs.service/jobid')
HOOK = HOME / 'mom_priv/hooks/hook_data'


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def output(*cmd):
    return sp.check_output(cmd, universal_newlines=True, timeout=60).strip()


def owner(*cmd, **kwargs):
    return sp.check_output(['runuser', '-u', 'labjob', '--', *cmd], universal_newlines=True,
                           cwd='/home/labjob', timeout=60, **kwargs).strip()


def inventory():
    info = ET.fromstring(output('nvidia-smi', '-q', '-x'))
    result = {}
    for gpu in info.findall('gpu'):
        mode = gpu.findtext('mig_mode/current_mig')
        require(mode in (None, 'Disabled', 'N/A'), 'MIG mode requires a separate test')
        name = 'nvidia' + str(int(gpu.findtext('minor_number')))
        identifier = gpu.findtext('uuid') or ''
        require(name not in result and re.fullmatch(
            r'GPU-[\da-fA-F]{8}(?:-[\da-fA-F]{4}){3}-[\da-fA-F]{12}', identifier),
            'Missing or ambiguous physical GPU identity')
        result[name] = identifier
    require(len(result) >= 2 and len(set(result.values())) == len(result), 'Need two physical GPUs')
    return result


def verify(grants, devices, rules, probe, count):
    granted = [name for name in grants if name.startswith('nvidia')]
    names = set(granted)
    require(len(granted) == len(names) == count and names <= devices.keys(), 'Wrong device grant')
    uuids = {devices[name][0] for name in names}
    for name, (_, major, minor) in devices.items():
        rights = set()
        for rule in rules:
            kind, pair, modes = rule.split()
            ma, mi = pair.split(':')
            if kind in ('a', 'c') and ma in ('*', str(major)) and mi in ('*', str(minor)):
                rights.update(modes)
        require((set('rw') <= rights) if name in names else not rights.intersection('rw'),
                'Device policy differs from grant')
    for key, target in [('opened', names), ('visible', uuids), ('cuda', uuids)]:
        require(len(probe[key]) == count and set(probe[key]) == target, key + ' differs from grant')
    return uuids


def wait_for(fn, message, seconds=120):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if fn():
            return
        time.sleep(1)
    raise RuntimeError(message)


def main():
    host = socket.gethostname()
    require(os.geteuid() == 0 and os.getenv('OPENPBS_GPU_LAB') == host and DEVICES.is_dir(),
            'Set OPENPBS_GPU_LAB to the exact dedicated cgroups v1 test hostname')
    require(not any(os.getenv(key) for key in
                    ('PBS_CONF_FILE', 'PBS_DEFAULT', 'PBS_SERVER', 'PBS_PRIMARY', 'PBS_SECONDARY')),
            'Remove PBS routing overrides before testing the local lab')
    conf = dict(line.split('=', 1) for line in Path('/etc/pbs.conf').read_text().splitlines()
                if line.startswith(('PBS_SERVER=', 'PBS_HOME=', 'PBS_PRIMARY=', 'PBS_SECONDARY=')))
    require(conf['PBS_SERVER'] in (host, socket.getfqdn(), host.split('.')[0])
            and conf['PBS_HOME'] == str(HOME) and not conf.get('PBS_PRIMARY')
            and not conf.get('PBS_SECONDARY'), 'Must target the local lab server')
    require(output('pgrep', '-xc', 'pbs_server.bin') == '1' and
            output('pgrep', '-xc', 'pbs_mom') == '1' and not output(BIN + 'qselect'),
            'Requires an idle isolated local MoM')
    server = Server(host, stat=False)
    server.set_op_mode(PTL_CLI)
    status, = server.status(SERVER)
    node, = server.status(NODE)
    require(status['job_history_enable'] == 'True' and node['state'] == 'free'
            and node['Mom'].split('.')[0] == host.split('.')[0], 'Expected one local free node')
    devices = {}
    for name, identifier in inventory().items():
        dev = (Path('/dev') / name).stat().st_rdev
        devices[name] = (identifier, os.major(dev), os.minor(dev))
    require(int(node['resources_available.ngpus']) == len(devices), 'GPU inventory mismatch')
    path = owner('mktemp', '-d', '/home/labjob/gpu-check.XXXXXXXX')
    require(re.fullmatch(r'/home/labjob/gpu-check\.[a-zA-Z0-9]+', path), 'Unexpected output path')
    source = Path(__file__).with_name('probe.py').read_text()
    body = """#!/bin/bash
set -eu
report=%s/"$PBS_JOBID.$(ps -o sid= -p $$ | tr -d ' ')"
while [[ ! -e $report.done ]]; do
    if [[ -e $report.request ]]; then
        rm -f "$report.request"
        python3 -c %s >"$report.tmp"
        mv "$report.tmp" "$report"
    fi
    sleep 1
done
""" % (path, shlex.quote(source))
    active = set()

    def launch(request):
        job = owner(BIN + 'qsub', '-q', 'lab', '-l', request, '-l', 'walltime=00:10:00',
                    '-r', 'y', '-k', 'oe', input=body)
        active.add(job)
        return job

    def sample(job, count, attempt=1):
        server.expect(JOB, {'job_state': 'R', 'run_count': attempt}, id=job,
                      max_attempts=60, interval=2)
        server.expect(JOB, {'session_id': (MATCH_RE, '^[1-9]')}, id=job)
        row, = server.status(JOB, id=job)
        report = path + '/' + job + '.' + str(int(row['session_id']))
        owner('rm', '-f', report)
        owner('touch', report + '.request')
        wait_for(lambda: sp.call(['runuser', '-u', 'labjob', '--', 'test', '-f', report]) == 0,
                 'Missing in-job CUDA report')
        probe = json.loads(owner('cat', report))
        grants = json.loads((HOOK / job).read_text()).get('device_names', [])
        policy = (DEVICES / job / 'devices.list').read_text().splitlines()
        ids = verify(grants, devices, policy, probe, count)
        print('PASS', job, 'attempt', attempt, 'GPU count', count, flush=True)
        return ids, report

    def finish(job, report):
        owner('touch', report + '.done')
        server.expect(JOB, {'job_state': 'F', 'Exit_status': 0}, id=job, extend='x')
        active.remove(job)
        wait_for(lambda: not any(p.exists() for p in
                 (DEVICES / job, HOOK / job, HOME / 'aux' / (job + '.env'))), 'Stale grant')

    try:
        for request, count in [('select=1:ncpus=1', 0), ('select=1:ncpus=1:ngpus=2', 2)]:
            job = launch(request)
            finish(job, sample(job, count)[1])
        left = launch('select=1:ncpus=1:ngpus=1')
        right = launch('select=1:ncpus=1:ngpus=1')
        first, report = sample(left, 1)
        second, other = sample(right, 1)
        require(first.isdisjoint(second), 'Concurrent grants overlap')
        require(set(output(BIN + 'qselect').splitlines()) == active,
                'Unexpected jobs before server restart')
        mom = output('pgrep', '-xo', 'pbs_mom')
        sp.check_call([BIN + 'qterm', '-t', 'quick'], timeout=60)
        wait_for(lambda: sp.call(['pgrep', '-x', 'pbs_server.bin'], stdout=sp.DEVNULL) == 1,
                 'Server did not stop')
        sp.check_call(['/opt/pbs/libexec/pbs_init.d', 'start'], timeout=180)
        require(output('pgrep', '-xo', 'pbs_mom') == mom, 'MoM restarted')
        require(sample(left, 1) == (first, report) and sample(right, 1) == (second, other),
                'Session or grants changed across restart')
        server.rerunjob(left)
        again, retry = sample(left, 1, 2)
        require(retry != report and again.isdisjoint(second), 'Stale or overlapping retry grant')
        require(sample(right, 1) == (second, other), 'Neighbor changed during rerun')
        finish(left, retry)
        finish(right, other)
        cpu = launch('select=1:ncpus=1')
        finish(cpu, sample(cpu, 0)[1])
        if os.getenv('OPENPBS_GPU_LEGACY') == '1':
            legacy = launch('ngpus=1')
            finish(legacy, sample(legacy, 1)[1])
        else:
            print('SKIP legacy request form')
    finally:
        for job in active:
            sp.call([BIN + 'qdel', job], timeout=60)


if __name__ == '__main__':
    main()
