#!/usr/bin/env python3
"""Compare a disposable controller's live jobs across restart, upgrade or restore."""
import json
from pathlib import Path
import sys

from ptl.lib.pbs_testlib import JOB, NODE, PTL_CLI, SERVER, Server
from ptl_history import compare_job
from recovery import output, require


def check(mode, mom_version):
    require(output('systemd-detect-virt', '--vm') == 'qemu'
            and Path('/run/openpbs-disposable-vm').is_file()
            and output('hostname', '-s') == 'pbs-lab'
            and not output('ip', 'route', 'show', 'default')
            and mode in ('record', 'verify'), 'Expected an isolated lab controller')
    server = Server('pbs-lab', stat=False)
    server.set_op_mode(PTL_CLI)
    version = output('rpm', '-q', '--qf', '%{VERSION}', 'openpbs-server')
    server.expect(SERVER, {'pbs_version': version, 'scheduling': 'False',
                           'job_history_enable': 'True', 'job_history_duration': '8760:00:00'})
    server.expect(NODE, {'pbs_version': mom_version, 'state': 'free'}, id='pbs-peer',
                  max_attempts=60, interval=2)
    saved = {}
    for name, state in [('seed', 'F'), ('array', 'H'), ('queued', 'Q'), ('running', 'R')]:
        job_id = Path('/root/' + name + '.id').read_text().strip()
        expected = {'Exit_status': '0'} if state == 'F' else {}
        row = compare_job(server, job_id, state, expected)
        fields = ['id', 'job_state', 'Job_Name', 'queue', 'Job_Owner', 'qtime']
        if state in ('R', 'F'):
            fields += ['exec_vnode', 'run_count', 'stime']
            require('pbs-peer' in row['exec_vnode'] and int(row['run_count']) == 1,
                    'Unexpected execution attempt')
        if state == 'R':
            fields.append('session_id')
            require(int(row['session_id']) > 0, 'Missing running job session')
        if name == 'array':
            for i in range(1, 4):
                server.expect(JOB, {'job_state': 'Q'}, id=job_id.replace('[]', '[%d]' % i),
                              extend='t', max_attempts=2)
        saved[name] = {key: row[key] for key in fields}
    path = Path('/root/ptl-before.json')
    if mode == 'record':
        with path.open('x') as target:
            json.dump(saved, target, sort_keys=True)
    else:
        require(json.loads(path.read_text()) == saved, 'Restored job attributes changed')
    print('PASS PTL', mode, version, mom_version, 'session', saved['running']['session_id'])


if __name__ == '__main__':
    check(*sys.argv[1:])
