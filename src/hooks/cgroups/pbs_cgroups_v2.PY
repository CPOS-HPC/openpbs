# SPDX-License-Identifier: AGPL-3.0-only
"""Opt-in CPU-only Linux unified hierarchy hook. See packaging/docs/CGROUPS-V2.md."""
import fcntl
import os
from pathlib import Path
import re

import pbs


ROOT = Path('/sys/fs/cgroup')
BASE = ROOT / 'system.slice/pbsjobsv2.service'
PERIOD = 100000


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def cpu_list(spec):
    values = set()
    for item in spec.strip().split(','):
        match = re.fullmatch(r'([0-9]+)(?:-([0-9]+))?', item)
        require(match, 'invalid CPU list')
        first = int(match[1])
        last = int(match[2] or first)
        require(first <= last, 'invalid CPU range')
        values.update(range(first, last + 1))
    return values


def allocation(job, host):
    cpus = memory = 0
    for chunk in job.exec_vnode.chunks:
        require(chunk.vnode_name == host, 'requires a single natural vnode')
        resources = {key: chunk.chunk_resources[key] for key in chunk.chunk_resources.keys()}
        require(not any(int(resources.get(key, 0)) for key in ('ngpus', 'nmics')),
                'accelerator requests are unsupported')
        cpus += int(resources.get('ncpus', 0))
        if 'mem' in resources:
            memory += int(pbs.size_to_kbytes(resources['mem'])) * 1024
    require(cpus > 0 and memory > 0, 'request positive ncpus and mem in select')
    page = os.sysconf('SC_PAGE_SIZE')
    return cpus, ((memory + page - 1) // page) * page


def leaf(jobid):
    require(re.fullmatch(r'[0-9]+(?:\[[0-9]+\])?\.[A-Za-z0-9_.-]+', jobid),
            'invalid PBS job ID')
    return BASE / ('job-' + jobid)


def read(path):
    return path.read_text().strip()


def check_host():
    conf = pbs.get_pbs_conf()
    home = conf.get('PBS_MOM_HOME') or conf['PBS_HOME']
    legacy = Path(home) / 'mom_priv/hooks/pbs_cgroups.HK'
    # MoM omits the enabled key for an enabled site hook.
    if legacy.exists():
        require('enabled=false' in read(legacy).lower().splitlines(),
                'disable the legacy cgroups hook before enabling v2')
    require(any(row.split()[1:3] == [str(ROOT), 'cgroup2']
                for row in Path('/proc/mounts').read_text().splitlines()),
            'requires a unified cgroup2 mount')
    require(not any(Path('/dev').glob('nvidia*')) and not Path('/dev/kfd').exists()
            and not any(Path('/dev/dri').glob('renderD*')), 'requires a CPU-only host')
    require({'cpu', 'cpuset', 'memory'} <= set(read(BASE / 'cgroup.subtree_control').split()),
            'missing delegated controllers')
    require(read(BASE / 'manager/cgroup.procs'), 'missing delegation service')


def remove(group):
    if group.exists():
        # No process migration, forced kills or reuse of a populated group.
        require('populated 0' in read(group / 'cgroup.events').splitlines(),
                'job cgroup still populated')
        group.rmdir()


def create(group, count, memory):
    remove(group)
    available = cpu_list(read(BASE / 'cpuset.cpus.effective'))
    for sibling in BASE.glob('job-*'):
        available -= cpu_list(read(sibling / 'cpuset.cpus'))
    require(len(available) >= count, 'insufficient unassigned CPUs')
    chosen = sorted(available)[:count]
    group.mkdir()
    try:
        for key, value in [('cpuset.mems', read(BASE / 'cpuset.mems.effective')),
                           ('cpuset.cpus', ','.join(map(str, chosen))),
                           ('cpu.max', '%d %d' % (count * PERIOD, PERIOD)),
                           ('memory.max', str(memory)), ('memory.swap.max', '0')]:
            (group / key).write_text(value)
        require(cpu_list(read(group / 'cpuset.cpus.effective')) == set(chosen),
                'effective CPU set changed')
    except Exception:
        group.rmdir()
        raise


def attach(group, pid, count, memory):
    require(pid > 1, 'invalid task PID')
    assigned = cpu_list(read(group / 'cpuset.cpus'))
    require(read(group / 'cpu.max') == '%d %d' % (count * PERIOD, PERIOD)
            and len(assigned) == count
            and cpu_list(read(group / 'cpuset.cpus.effective')) == assigned
            and read(group / 'memory.max') == str(memory)
            and read(group / 'memory.swap.max') == '0', 'job limits changed')
    (group / 'cgroup.procs').write_text(str(pid))


def dispatch(event):
    if event.type == pbs.EXECHOST_STARTUP:
        return
    job = event.job
    group = leaf(job.id)
    if event.type in (pbs.EXECJOB_END, pbs.EXECJOB_ABORT):
        remove(group)
    elif event.type == pbs.EXECJOB_EPILOGUE:
        if group.exists():
            events = dict(line.split() for line in read(group / 'memory.events').splitlines())
            if int(events.get('oom_kill', 0)):
                pbs.logjobmsg(job.id, 'cgroup v2 memory limit exceeded (oom_kill)')
    elif event.type == pbs.EXECJOB_RESIZE:
        raise ValueError('resize unsupported for exclusive CPU sets')
    else:
        count, memory = allocation(job, pbs.get_local_nodename())
        if event.type == pbs.EXECJOB_BEGIN:
            create(group, count, memory)
        elif event.type == pbs.EXECJOB_LAUNCH:
            # The MoM forks the job starter before invoking the launch hook.
            attach(group, os.getppid(), count, memory)
        elif event.type == pbs.EXECJOB_ATTACH:
            attach(group, int(event.pid), count, memory)
        else:
            raise ValueError('unsupported event')


def main():
    event = pbs.event()
    try:
        check_host()
        fd = os.open(str(BASE), os.O_RDONLY | os.O_DIRECTORY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            dispatch(event)
        finally:
            os.close(fd)
    except Exception as error:
        reason = str(error) if isinstance(error, (OSError, ValueError)) else type(error).__name__
        message = 'pbs_cgroups_v2 event %s: %.180s' % (event.type, reason)
        pbs.logmsg(pbs.EVENT_ERROR, message)
        if event.type in (pbs.EXECJOB_BEGIN, pbs.EXECJOB_LAUNCH):
            event.job.Hold_Types = pbs.hold_types("s")
            event.job.rerun()
        event.reject(message)
        return
    event.accept()


if __name__ in ('builtins', '__builtin__'):
    main()
