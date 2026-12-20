import re
from pathlib import Path

import jobs as lab

lab.check_guest()
total = int(re.search(r"MemTotal:\s+(\d+)", Path("/proc/meminfo").read_text())[1])
expected = total - 131072
print("MemTotal KiB", total, "expected KiB", expected)
assert int((lab.BASE / "memory.max").read_text()) == expected * 1024
s = lab.output("/opt/pbs/bin/pbsnodes", "-av")
for field in ("mem", "vmem"):
    m = re.search(r"resources_available\." + field + r" = (\d+)([kmgt])b", s)
    assert m and int(m[1]) * 1024 ** "kmgt".index(m[2]) == expected, m
print("PASS publish mem and vmem, reserve 128 MiB and parent readback")

body = """exec python3 - <<'CHECK'
import os,errno,resource
from pathlib import Path
def probe(i,flags,ok):
    try:
        fd=os.open('/dev/ttyS%d'%i, flags|os.O_NONBLOCK|os.O_NOCTTY)
    except OSError as exc:
        assert not ok and exc.errno == errno.EPERM,exc
    else:
        os.close(fd)
        assert ok
probe(2,os.O_RDONLY,True)
probe(2,os.O_RDWR,False)
probe(3,os.O_RDONLY,False)
assert resource.getrlimit(resource.RLIMIT_AS) == (128<<20,128<<20),resource.getrlimit(resource.RLIMIT_AS)
print("PASS")
CHECK"""
j = lab.output(
    "runuser",
    "-u",
    "labjob",
    "--",
    lab.BIN + "qsub",
    "-q",
    "lab",
    "-k",
    "oe",
    "-l",
    "select=1:ncpus=1:mem=64mb:vmem=64mb",
    "-l",
    "pvmem=128mb",
    input="#!/bin/bash\n" + body + "\n",
    cwd="/home/labjob",
)
row = lab.wait(j, "F")
lab.cleaned(j)
print("custom allow rule, memsw and pvmem", j, row.get("Exit_status"), row.get("resources_used"))
assert row["Exit_status"] == 0 and not (Path("/var/spool/pbs/aux") / (j + ".env")).exists()
print("PASS memory, custom rules, aux cleanup")
