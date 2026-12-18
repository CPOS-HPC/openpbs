#!/usr/bin/env python3
"""Observe a single cold PBS start in the offline Rocky release lab."""
import json
import os
from pathlib import Path
import re
import socket
import subprocess as sp
import time


def output(*cmd):
    return sp.check_output(cmd, universal_newlines=True).strip()


def require(ok, message):
    if not ok:
        raise SystemExit(message)


def probe(*args, owner=True):
    prefix = ['runuser', '-u', 'labjob', '--'] if owner else []
    result = sp.run(prefix + ['timeout', '-k', '1', '5',
                     '/opt/pbs/bin/' + args[0], *args[1:]], stdout=sp.PIPE,
                    stderr=sp.DEVNULL, universal_newlines=True, timeout=15)
    return result.stdout if result.returncode == 0 else ''


def recovery_summary(records, version, history_count):
    """Only the two baseline releases predate job recovery instrumentation."""
    if version in ('23.06.06', '26.12.01'):
        return None
    rows = [x.split(';job_recovery ', 1)[1] for x in records if ';job_recovery rows=' in x]
    require(len(rows) == 1, 'Expected exactly one job recovery summary')
    metrics = {k: int(v) for k, v in (item.split('=') for item in rows[0].split())}
    required = {'rows', 'result', 'decode_failures', 'init_failures', 'total_us', 'db_us',
                'callbacks_us', 'reconstruct_us', 'enqueue_us', 'resolver_calls',
                'resolver_failures', 'resolver_us'}
    require(required <= metrics.keys() and min(metrics.values()) >= 0
            and metrics['rows'] == metrics['result'] >= history_count
            and not any(metrics[k] for k in ('decode_failures', 'init_failures', 'resolver_failures')),
            'Incomplete recovery ' + repr(metrics))
    return metrics


def benchmark():
    require(os.geteuid() == 0 and Path('/run/openpbs-disposable-vm').is_file()
            and socket.gethostname().split('.')[0] == 'pbs-lab'
            and output('systemd-detect-virt', '--vm') == 'qemu'
            and os.listdir('/sys/class/net') == ['lo']
            and Path('/root/queued.id').is_file(), 'Expected a seeded offline VM')
    require(output('systemctl', 'show', 'pbs', '-p', 'ActiveState') == 'ActiveState=inactive'
            and sp.call(['pgrep', '-x', 'pbs_server.bin']) == 1, 'Start with PBS stopped')
    version = output('rpm', '-q', '--qf', '%{VERSION}', 'openpbs-server')
    logs = Path('/var/spool/pbs/server_logs')
    offsets = {p: p.stat().st_size for p in logs.glob('[0-9]*') if p.is_file()}
    results = {'rpm': output('rpm', '-q', 'openpbs-server')}

    start = time.monotonic()

    def milestone(key):
        results[key] = round(time.monotonic() - start, 3)
        print(key, results[key], flush=True)

    sp.check_call(['systemctl', '--no-block', 'start', 'pbs'])
    while time.monotonic() - start < 1800:
        if 'process_s' not in results:
            if sp.call(['pgrep', '-x', 'pbs_server.bin'], stdout=sp.DEVNULL) == 0:
                milestone('process_s')
            else:
                time.sleep(0.25)
                continue
        if 'qstat_s' not in results:
            server = probe('qstat', '-Bf')
            if 'pbs_version = ' + version in server:
                milestone('qstat_s')
                for setting in ('job_history_enable = True', 'job_history_duration = 8760:00:00',
                                'scheduling = False'):
                    require(setting in server, 'Unexpected setting, expected ' + setting)
            else:
                time.sleep(2)
                continue
        # The server suppresses the MoM version for ordinary users.
        nodes = probe('pbsnodes', '-av', owner=False)
        # A persisted version alone does not establish a new registration.
        records = []
        for path in sorted(logs.glob('[0-9]*')):
            if path.is_file():
                with path.open('rb') as f:
                    f.seek(offsets.get(path, 0))
                    records.extend(f.read().decode('utf8', 'replace').splitlines())
        state = re.search(r'^\s*state = (.+)$', nodes, re.M)
        if (state and state.group(1) in ('free', 'offline') and 'pbs_version = ' + version in nodes
                and any(re.search(r';pbs-lab(?:\.lab\.invalid)?;node up$', x) for x in records)):
            milestone('mom_s')
            results['node_state'] = state.group(1)
            break
        require(time.monotonic() - start - results['qstat_s'] < 180,
                'MoM registration timeout ' + repr(results))
        time.sleep(1)
    else:
        raise SystemExit('PBS readiness timeout ' + repr(results))
    require(sum(';Server pid = ' in x and ' ready' in x for x in records) == 1,
            'Expected exactly one server start, complete the upgrade before measuring')
    fixture = Path('/lab/history.count')
    history_count = int(fixture.read_text()) if fixture.exists() else 220001
    require(history_count in (220001, 250001), 'Unexpected synthetic history count')
    metrics = recovery_summary(records, version, history_count)
    if metrics is not None:
        results['job_recovery'] = metrics
    print('BENCHMARK', json.dumps(results, sort_keys=True), flush=True)


if __name__ == '__main__':
    benchmark()
