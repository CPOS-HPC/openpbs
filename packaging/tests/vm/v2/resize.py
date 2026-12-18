"""Synthetic PBS resize events with live tasks and real kernel controllers."""
import fcntl
import os
from pathlib import Path
import runpy
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import patch

import jobs as lab


def run():
    lab.check_guest()
    source = Path('/var/spool/pbs/mom_priv/hooks/pbs_cgroups_v2.PY')
    pbs = SimpleNamespace(EXECHOST_STARTUP=1, EXECHOST_PERIODIC=2, EXECJOB_BEGIN=3,
                          EXECJOB_LAUNCH=4, EXECJOB_ATTACH=5, EXECJOB_EPILOGUE=6,
                          EXECJOB_END=7, EXECJOB_ABORT=8, EXECJOB_RESIZE=9,
                          EXECJOB_POSTSUSPEND=10, EXECJOB_PRERESUME=11,
                          get_local_nodename=lambda: 'pbs-lab', size_to_kbytes=int)
    with patch.dict(sys.modules, pbs=pbs):
        hook = runpy.run_path(str(source))['main'].__globals__
    base = lab.BASE / 'lab-resize'
    hook.update(BASE=base, STATE=Path('/run/lab-resize-grants'))
    lab.require(not hook['STATE'].exists() and not any(lab.BASE.glob('job-*'))
                and not base.exists() and hook['gpu_inventory']() is None,
                'Expected empty CPU-only fixture')
    chunk = SimpleNamespace(vnode_name='pbs-lab', chunk_resources={'ncpus':1, 'mem':65536})
    job = SimpleNamespace(id='1.pbs-lab', Resource_List={},
                          exec_vnode=SimpleNamespace(chunks=[chunk]))
    event = SimpleNamespace(type=pbs.EXECJOB_RESIZE, job=job)
    group, other = hook['leaf'](job.id), hook['leaf']('2.pbs-lab')
    base.mkdir()
    try:
        (base / 'cgroup.subtree_control').write_text('+cpuset +cpu +memory')
        hook['create'](group, 1, 64 << 20)
        hook['create'](other, 1, 64 << 20)
        snapshot = (other/'cpuset.cpus').read_text()
        with subprocess.Popen(['/bin/sleep', '90']) as worker:
            try:
                hook['attach'](group, worker.pid, 1, 64 << 20)
                inode = group.stat().st_ino
                chunk.chunk_resources.update(ncpus=2, mem=98304)
                try:
                    hook['dispatch'](event)
                except ValueError as exc:
                    lab.require('insufficient unassigned CPUs' in str(exc), str(exc))
                else:
                    raise RuntimeError('Two-CPU fixture should have rejected overcommit')
                lab.require(snapshot == (other/'cpuset.cpus').read_text() and
                            int((group/'memory.max').read_text()) == 64 << 20,
                            'Neighbor or original limits changed')
                hook['remove'](other)
                for count, mb in [(2,96), (1,64)]:
                    chunk.chunk_resources.update(ncpus=count, mem=mb*1024)
                    hook['dispatch'](event)
                    lab.require(group.stat().st_ino == inode and worker.poll() is None
                                and len(os.sched_getaffinity(worker.pid)) == count
                                and int((group/'memory.max').read_text()) == mb << 20
                                and (group/'cpu.max').read_text().strip() == '%d 100000' % (count*100000),
                                'Resize kernel readback failed')
                print('PASS busy resize 1/2/1 CPUs, 64/96/64 MiB and neighbor protection')
            finally:
                if worker.poll() is None:
                    worker.terminate()
    finally:
        for leaf in (group, other):
            if leaf.exists():
                hook['remove'](leaf)
        base.rmdir()


if __name__ == '__main__':
    lab.check_guest()
    lock = os.open(str(lab.BASE), os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        run()
    finally:
        os.close(lock)
