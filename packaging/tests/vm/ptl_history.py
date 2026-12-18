#!/usr/bin/env python3
"""Check native history as the job owner and through the PTL CLI backend."""
import json
from pathlib import Path
import re

from ptl.lib.pbs_testlib import JOB, NODE, PTL_CLI, SERVER, Server
from recovery import output, require


def owner(*args):
    return output('runuser', '-u', 'labjob', '--', '/opt/pbs/bin/qstat', *args)


def compare_job(server, job_id, state, expected=None):
    row, = server.status(JOB, id=job_id, extend='x')
    legacy = owner('-xf', job_id)
    data = json.loads(owner('-xf', '-F', 'json', job_id))['Jobs']
    require(list(data) == [job_id] and row['id'] == job_id, 'Job ID mismatch')
    require('Job Id: ' + job_id in legacy, 'Missing legacy history')
    require(job_id.split('.')[0] in owner('-x', job_id), 'Missing short history')
    fields = {'job_state': state, 'Job_Name': row['Job_Name'], 'queue': 'lab'}
    fields.update(expected or {})
    for key, value in fields.items():
        require(str(row[key]) == value and str(data[job_id][key]) == value
                and re.search(r'^\s*' + re.escape(key + ' = ' + value) + r'\s*$', legacy, re.M),
                'PTL/legacy/JSON mismatch for ' + key)
    return row


def check_seed():
    require(output('systemd-detect-virt', '--vm') == 'qemu'
            and Path('/run/openpbs-disposable-vm').is_file()
            and output('hostname', '-s') == 'pbs-lab'
            and not output('ip', 'route', 'show', 'default'), 'Expected an isolated lab')
    server = Server('pbs-lab', stat=False)
    server.set_op_mode(PTL_CLI)
    status, = server.status(SERVER)
    require(status['job_history_enable'] == 'True' and status['job_history_duration'] == '8760:00:00',
            'Expected one year of native history')
    version = output('rpm', '-q', '--qf', '%{VERSION}', 'openpbs-server')
    require(status['pbs_version'] == version, 'Unexpected server version')
    node, = server.status(NODE, id='pbs-lab')
    require(node['pbs_version'] == version and node['state'] in ('offline', 'free'),
            'MoM is not ready')
    compare_job(server, '1000365.pbs-lab', 'F', {'Job_Name': 'hist365', 'Exit_status': '0'})
    for name, state in [('held', 'H'), ('queued', 'Q'), ('array', 'H')]:
        job_id = Path('/root/' + name + '.id').read_text().strip()
        compare_job(server, job_id, state)
        if name == 'array':
            for i in range(1, 4):
                server.expect(JOB, {'job_state': 'Q'}, id=job_id.replace('[]', '[%d]' % i),
                              extend='t', max_attempts=2)
    print('PASS PTL history, array, held, queued and MoM', version, node['state'])


if __name__ == '__main__':
    check_seed()
