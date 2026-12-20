#!/usr/bin/env python3
"""Differentiate scheduler shortage from a device controller setup failure."""
import os
from pathlib import Path
import subprocess as sp
import time

from ptl.lib.pbs_testlib import JOB, PTL_CLI, Server
from recovery import output, require

CONFIG = Path(__file__).with_name('cgroups.sh')


def submit(request):
    return sp.check_output(['runuser', '-u', 'labjob', '--', '/opt/pbs/bin/qsub',
                            '-q', 'lab', '-k', 'oe', '-l', request, '-N', 'faultlab'],
                           input='exit 91\n', universal_newlines=True,
                           cwd='/home/labjob').strip()


def test_faults():
    require(os.geteuid() == 0 and Path('/run/openpbs-disposable-vm').is_file()
            and output('systemd-detect-virt', '--vm') in ('qemu', 'kvm')
            and output('hostname', '-s') == 'pbs-lab' and os.listdir('/sys/class/net') == ['lo']
            and not list(Path('/dev').glob('nvidia*')), 'Requires a GPU-free disposable lab')
    server = Server('pbs-lab', stat=False)
    server.set_op_mode(PTL_CLI)
    sp.check_call(['/opt/pbs/bin/qmgr', '-c', 'set node pbs-lab resources_available.ngpus=0'])
    for request in ('select=1:ncpus=1:ngpus=1', 'ngpus=1'):
        job = submit(request)
        try:
            for _ in range(45):
                row, = server.status(JOB, id=job, extend='x')
                require(row['job_state'] == 'Q', 'Unexpected dispatch with empty inventory')
                if 'Insufficient amount of resource: ngpus' in row.get('comment', ''):
                    break
                time.sleep(2)
            else:
                raise SystemExit('Missing inventory diagnosis')
            require(row['Resource_List.ngpus'] == '1', 'Unexpected GPU count')
            print('PASS insufficient inventory', request, flush=True)
        finally:
            sp.check_call(['/opt/pbs/bin/qdel', job])
    try:
        sp.check_call(['bash', str(CONFIG), 'bad-device'])
        job = submit('select=1:ncpus=1:mem=64mb')
        server.expect(JOB, {'job_state': 'H', 'Hold_Types': 's'}, id=job,
                      max_attempts=45, interval=2)
        logs = Path('/var/spool/pbs/mom_logs')
        require(any('for job ' + job + ' ' in line and 'CgroupLimitError' in line
                    and 'devices.allow' in line for p in logs.glob('[0-9]*')
                    for line in p.read_text(errors='replace').splitlines()),
                'Missing device setup diagnosis')
        print('PASS device setup failure, system hold', flush=True)
        sp.check_call(['/opt/pbs/bin/qdel', job])
    finally:
        sp.check_call(['bash', str(CONFIG), 'reset'])


if __name__ == '__main__':
    test_faults()
