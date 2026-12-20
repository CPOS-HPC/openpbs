import os
import time
from pathlib import Path

import jobs as j

j.check_guest(v2=False)
base = Path("/sys/fs/cgroup")


def group(k, job):
    return base / k / "pbs_jobs.service/jobid" / job


def live(job, attempt=1):
    for i in range(45):
        sid = int(j.wait(job, "R", attempt)["session_id"])
        if all(
            group(k, job).exists()
            and str(sid) in (group(k, job) / "cgroup.procs").read_text().split()
            for k in ("memory", "devices", "cpu", "cpuacct", "cpuset")
        ):
            break
        time.sleep(1)
    else:
        raise RuntimeError("missing group or session")
    cpus = (group("cpuset", job) / "cpuset.cpus").read_text().strip()
    assert cpus.isdigit() and os.sched_getaffinity(sid) == {int(cpus)}
    assert (group("cpuset", job) / "cpuset.mems").read_text().strip() == "0"
    assert int((group("cpu", job) / "cpu.cfs_period_us").read_text()) == 100000
    assert int((group("cpu", job) / "cpu.cfs_quota_us").read_text()) == 100000
    assert int((group("memory", job) / "memory.limit_in_bytes").read_text()) == 64 << 20
    assert int((group("cpuacct", job) / "cpuacct.usage").read_text()) > 0
    return sid, cpus


def delete(job):
    j.output(j.BIN + "qdel", job)
    j.wait(job, "F")
    j.ACTIVE.discard(job)
    for i in range(30):
        if not any(
            group(k, job).exists() for k in ("memory", "devices", "cpu", "cpuacct", "cpuset")
        ):
            return
        time.sleep(1)
    raise RuntimeError("residual cgroup")


for i in (2, 3):
    j.output(
        "runuser",
        "-u",
        "labjob",
        "--",
        "python3",
        "-c",
        'import os;os.close(os.open("/dev/ttyS%d",os.O_RDWR|os.O_NOCTTY|os.O_NONBLOCK))' % i,
    )
try:
    a, b = j.submit("exec sleep 480"), j.submit("exec sleep 480")
    x, y = live(a), live(b)
    assert x[1] != y[1]
    print("PASS v1 cpu, cpuacct, cpuset, memory, devices membership and disjoint affinity", x, y)
    joined = j.output(
        "runuser",
        "-u",
        "labjob",
        "--",
        j.BIN + "pbs_attach",
        "-j",
        a,
        "-s",
        "/bin/cat",
        "/proc/self/cgroup",
        cwd=str(j.HOME),
    )
    assert sum(l.endswith("/jobid/" + a) for l in joined.splitlines()) >= 4, joined
    print("PASS v1 attach")
    j.output(j.BIN + "qsig", "-s", "suspend", a)
    j.wait(a, "S")
    j.output(j.BIN + "qsig", "-s", "resume", a)
    assert live(a) == x and live(b) == y
    print("PASS v1 suspend and resume")
    j.output(j.BIN + "qrerun", a)
    assert live(a, 2)[0] != x[0] and live(b) == y
    delete(a)
    delete(b)
    print("PASS v1 rerun and cleanup")
    d = j.submit("""exec python3 - <<'END'
import errno,os
for i,access,ok in ((2,os.O_RDONLY,True),(2,os.O_RDWR,False),(3,os.O_RDONLY,False)):
    try: fd=os.open('/dev/ttyS%d'%i,os.O_NOCTTY|os.O_NONBLOCK|access)
    except OSError as err: assert not ok and err.errno==errno.EPERM
    else: os.close(fd); assert ok
END""")
    row = j.wait(d, "F")
    j.ACTIVE.discard(d)
    assert row["Exit_status"] == 0, row["Exit_status"]
    print("PASS v1 serial read-only and unauthorized access denied")
finally:
    for job in list(j.ACTIVE):
        delete(job)
