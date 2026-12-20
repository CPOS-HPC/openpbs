import os
import signal
import subprocess as sp
import sys
import time
from pathlib import Path

import jobs as lab

v2 = sys.argv[1] == "v2"
if v2:
    lab.check_guest()
    root = lab.BASE

    def leaf(job):
        return root / ("job-" + job)

    check = lab.live
else:
    lab.check_guest(v2=False)
    root = Path("/sys/fs/cgroup/memory/pbs_jobs.service/jobid")

    def leaf(job):
        return root / job

    def check(job):
        sid = int(lab.wait(job, "R", 1)["session_id"])
        assert str(sid) in (leaf(job) / "cgroup.procs").read_text().split()
        assert int((leaf(job) / "memory.limit_in_bytes").read_text()) == 67108864
        return sid, os.sched_getaffinity(sid)

    assert "enabled = true" in lab.output(lab.BIN + "qmgr", "-c", "list hook pbs_cgroups")
assert root.exists() and not lab.output(lab.BIN + "qselect")
job = lab.submit("exec sleep 480")
try:
    before = check(job)
    inode = leaf(job).stat().st_ino
    assert lab.output(lab.BIN + "qselect") == job
    old = int(lab.output("pgrep", "-x", "pbs_mom"))
    assert os.readlink("/proc/%s/exe" % old) == "/opt/pbs/sbin/pbs_mom"
    print("MoM before", old, job, before, inode)
    os.kill(old, signal.SIGINT)
    for _ in range(60):
        if not Path("/proc/%d" % old).exists():
            break
        time.sleep(1)
    assert not Path("/proc/%d" % old).exists()
    assert leaf(job).stat().st_ino == inode
    sp.check_call(["systemd-run", "--property=RemainAfterExit=yes", "/opt/pbs/sbin/pbs_mom", "-p"])
    time.sleep(20)
    new = int(lab.output("pgrep", "-x", "pbs_mom"))
    assert old != new and lab.output(lab.BIN + "qselect") == job
    assert check(job) == before and leaf(job).stat().st_ino == inode
    print("MoM after", new, job, before, inode)
finally:
    lab.output(lab.BIN + "qdel", job)
    lab.wait(job, "F")
    for _ in range(30):
        if not leaf(job).exists():
            break
        time.sleep(1)
    assert not leaf(job).exists()
print(
    "PASS live single-host MoM restart preserves session, attempt, affinity, limit and inode, then qdel"
)
