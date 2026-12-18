# Opt-in cgroups v2 for CPU jobs

26.12.04 adds a separate site hook, `pbs_cgroups_v2`. Both cgroups hooks ship
disabled. Leave an existing v1 deployment on `pbs_cgroups`. The RPM does
not switch the kernel hierarchy, install a delegation service or turn on
either hook. Use the v2 preview only in a dedicated, disposable CPU lab.
The server distributes an enabled hook to its MoMs, so one incompatible
host in that server's pool can cause job or node failures.

## Scope

Use a single natural vnode with positive total ncpus and mem in exec_vnode,
for example `qsub -l select=1:ncpus=1:mem=64mb job.sh`. The hook gives each
job a disjoint set of logical CPUs within the delegated subtree, a quota
of 100000 microseconds per CPU per 100000 microsecond period, a page-rounded
memory.max and zero memory.swap.max. Other services and SMT siblings can
still compete for physical cores. Set scheduler capacity and OS memory
headroom separately. PBS resource accounting remains unchanged.

The begin event creates the leaf. Launch places the job starter there
before exec, and attach moves the requested PID after checking the limits.
Epilogue logs kernel oom_kill events. End and abort remove empty leaves.
A busy leaf is preserved. Inspect cgroup.events and cgroup.procs before
intervening. There is no background reconciliation. Setup and launch
errors request a system hold and rerun, then reject the event. Check
the MoM log and vnode state before releasing any hold.

Resize and multi-vnode jobs are unsupported. Use no GPUs or other
accelerators in this pool. The hook rejects positive ngpus or nmics in
the allocation and checks common device paths. These checks provide no
device isolation. Device filtering, physical GPU tests, NUMA placement,
multi-host execution and recovery of stale groups remain open.

## Start a drained lab

1. Check `qselect`, the server hook list and the state of every MoM.
   Drain existing jobs and prevent new submissions during the change.
   Use the [VM preflight](../tests/vm/v2/README.md) to verify the unified
   hierarchy and controllers. Never enable both hooks. Leave the v1 hook
   disabled and confirm its state has reached the MoM.
2. Wait for the guest to finish booting. With PBS stopped, run the
   following on the execution host from the repository root as root.
   The [example service](../examples/cgroups-v2/pbsjobsv2.service)
   lives only until reboot. Its manager moves into a child leaf before
   enabling the three controllers. Wait for the files even if systemd
   reports the service as active.

```bash
set -eu
install -m 0644 packaging/examples/cgroups-v2/pbsjobsv2.service /run/systemd/system/
systemctl daemon-reload
systemctl start pbsjobsv2.service
base=/sys/fs/cgroup/system.slice/pbsjobsv2.service
ready() {
    test -n "$(cat "$base/manager/cgroup.procs")" &&
    grep -qw cpu "$base/cgroup.subtree_control" &&
    grep -qw cpuset "$base/cgroup.subtree_control" &&
    grep -qw memory "$base/cgroup.subtree_control"
}
for i in {1..30}; do ready && break; sleep 1; done
systemctl is-active pbsjobsv2.service
ready
systemctl start pbs
```

3. On the server, inspect `qmgr -c 'list hook pbs_cgroups_v2'`. On a
   fresh 26.12.04 install the disabled site hook already exists. If an
   upgraded lab lacks the hook, create it using the following commands.
   Review existing customizations before importing any replacement.

```bash
qmgr -c 'create hook pbs_cgroups_v2 enabled=false'
qmgr -c 'set hook pbs_cgroups_v2 event="exechost_startup,execjob_begin,execjob_launch,execjob_attach,execjob_epilogue,execjob_end,execjob_abort,execjob_resize"'
qmgr -c 'set hook pbs_cgroups_v2 order=101,alarm=30,fail_action=offline_vnodes'
qmgr -c 'import hook pbs_cgroups_v2 application/x-python default /opt/pbs/lib/python/altair/pbs_hooks/pbs_cgroups_v2.PY'
```

4. Check `qmgr -c 'list hook pbs_cgroups'` for enabled = false. Opt in with
   `qmgr -c 'set hook pbs_cgroups_v2 enabled=true'`. Wait for distribution.
   Compare the server's installed PY file with the copy under
   `$PBS_HOME/mom_priv/hooks` on the MoM and verify `pbsnodes -av`.
   Run the [job checks](../tests/vm/v2/README.md) before admitting work.

## Disable

Drain all jobs again. Check that no job-* leaves remain, then run
`qmgr -c 'set hook pbs_cgroups_v2 enabled=false'`. Verify the disabled
state on the server and its propagation to the MoM before stopping
`pbsjobsv2.service`. Stopping or restarting this unit can kill tasks in
the subtree. The hook configuration persists across reboot while the
example unit does not. Disable the hook before rebooting this lab.
To return to v1, boot the separate v1 disk and use its original hook
and configuration. There is no automatic fallback between hierarchies.
