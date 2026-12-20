import jobs as lab

lab.check_guest()
j = lab.submit("exec sleep 120")
print("NUMA_JOB", j)
try:
    sid, cpu = lab.live(j)
    row = lab.wait(j, "R")
    group = lab.BASE / ("job-" + j)
    print(row["exec_vnode"], sid, cpu, (group / "cpuset.mems.effective").read_text())
    assert (
        "pbs-lab[0]" in row["exec_vnode"]
        and (group / "cpuset.mems.effective").read_text().strip() == "0"
    )
    print("PASS NUMA vnode and memory fence")
finally:
    lab.output(lab.BIN + "qdel", j)
    lab.wait(j, "F")
    lab.cleaned(j)
