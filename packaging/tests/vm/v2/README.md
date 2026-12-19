# Unified hierarchy lab

For [native EL9 and EL10 packages](../../../docs/NATIVE-EL9-EL10.md),
install the corresponding RPMs directly on the guest. The EL8 payload
steps below describe the earlier cross-release kernel tests.

Use the [private QEMU lab](../README.md) and rebuild its ISO before
starting guests. No accelerator, host filesystem or external network is
needed. Set `LAB_MEMORY_MIB=6144` for these probes. Use separate directories and read-only backing disks per release.
For the kernel probe the ISO needs the lab scripts only. Do not run the
EL8 provisioning transaction on later releases.

1. Verify the Rocky GenericCloud Base x86_64 image against the official
   CHECKSUM for [9](https://download.rockylinux.org/pub/rocky/9/images/x86_64/)
   or [10](https://download.rockylinux.org/pub/rocky/10/images/x86_64/).
   Put it at base.qcow2. Start a guest with
   `ROCKY_MAJOR=9 bash "$LAB/launch.sh" unified base` or substitute 10.
   Both models include an emulated VGA device for firmware boot, with
   display output disabled. The 10 guest uses QEMU's max CPU model.
2. For Rocky 8.10 use a disposable copy of the provisioned EL8 parent.
   Retain the original v1 disk. In the disposable guest run
   `grubby --update-kernel=ALL --args="systemd.unified_cgroup_hierarchy=1 cgroup_no_v1=all swapaccount=1"`.
   On a BIOS image whose BLS entries still use the original kernelopts,
   append the three options to their options lines in /boot/loader/entries.
   Shut down, protect the disk and boot a new child. Check /proc/cmdline
   and require cgroup2fs at /sys/fs/cgroup before proceeding.
3. Wait for LAB_READY. Send `bash /lab/v2/probe.sh` through the private
   FIFO. Require PASS and LAB_RC=0. Finish with `sync && systemctl poweroff`.
   Always stop the guest before creating a child.

The [delegated unit](https://systemd.io/CGROUP_DELEGATION/) owns only its
subtree. The probe moves the keeper into its own leaf before enabling
controllers, moves a subshell into a sibling leaf and checks CPU affinity,
quota, memory and swap settings. It removes the leaf and stops the test
unit. This tests the [kernel interfaces](https://docs.kernel.org/admin-guide/cgroup-v2.html)
independently of PBS jobs, RPM compatibility and GPU access.

## Initial probe results

All three disposable guests passed the process placement, controller
readback, affinity and cleanup checks with SELinux enforcing. Each guest
used four emulated CPUs, 6 GiB RAM and loopback only.

| Rocky | Kernel | systemd | QEMU CPU | Image SHA-256 |
|---|---|---|---|---|
| 8.10 | 4.18.0-553.el8_10 | 239 | Nehalem | See the provisioned [EL8 lab](../README.md) |
| 9.9 | 5.14.0-741.22.1.el9_9 | 252 | Nehalem | `4f88f4209de50813d8054ab97309e7169a580206a0c4ea04f375d36c4846d50e` |
| 10.3 | 6.12.0-264.16.1.el10_3 | 257 | max | `68eae06d402c8b19e7dca06e85bdc43a3476089afa3ee20d93d0d43cf9871e9e` |

Run the probe before starting PBS. On EL8, starting delegation after
PBS was already running exposed only io, memory and pids in the test
unit. Stopping PBS and starting delegation first exposed cpu and cpuset
as well. Do not bypass a failed probe. Keep the EL8 Nehalem model. A
trial with max failed RPM database signature checks and was discarded.

## Testing the packaged hook

Use separate overlays for the v1 and v2 cases. Keep the original v1
parent unchanged. Boot with no NIC, no swap, no GPU, SELinux enforcing
and four vCPUs. Wait for steady boot. An exploratory EL8 boot under TCG
reported a systemd soft lockup during an early probe. That run was
discarded and the cause is unresolved.

1. Populate the lab media with the new EL8 packages. In each EL8 guest
   run `bash /lab/scenario.sh install new`, check that both site hooks
   are disabled via qmgr and run `bash /lab/scenario.sh jobs` once.
   This creates the lab queue and a two-CPU natural vnode. On v1 run
   `bash /lab/cgroups.sh configure`, `python3 -B /lab/memory.py` and
   `python3 -B /lab/faults.py`. Stop the guest.
2. On unified EL8 drain and stop PBS, then follow the
   [activation instructions](../../../docs/CGROUPS-V2.md). The lab ISO
   includes the service under /lab/v2. Run `python3 -B /lab/v2/jobs.py`
   and then `python3 -B /lab/v2/jobs.py --restart` as root. The second
   invocation stops only the PBS server via quick shutdown and starts
   the missing components. It waits for qstat and checks the original
   MoM PID, job session, attempt, limits and CPU. Use systemd on EL8.
   Starting the init script directly from the serial console produced
   SELinux denials for PostgreSQL status files during development.
3. Drain and disable the hook as documented. Check an ordinary job
   without mem completes after stopping the delegation unit. Stop PBS,
   confirm the database has stopped, power off and wait for QEMU to exit.
   Use this disk as the read-only EL8 parent for the other guests.
4. On Rocky 9 and 10, use fresh guest disks and a separate copy-on-write
   payload overlay per guest. In each private directory make the stopped
   EL8 disk and its entire backing chain available, with the leaf named
   elpayload.qcow2 and mode 0400. For example, on the host run

   ```bash
   LAB_MEMORY_MIB=6144 ROCKY_MAJOR=9 LAB_EL8_PARENT=elpayload \
       bash "$LAB/launch.sh" unified base &
   ```

   Change the major to 10 for the other guest. Wait for steady boot
   and run the delegated unit steps on the guest without starting PBS.
   Run `bash /lab/v2/payload.sh` in the VM. The script expects the
   provisioned EL8 root on /dev/vdb5. It mounts the guest's proc, dev and
   sys into the payload, sets guest-only PostgreSQL SELinux labels and
   starts the payload's PostgreSQL on port 15007 with a private log.
   It never mounts a host path. Require both hooks disabled. Copy
   /lab/v2/jobs.py to /srv/rocky8/root/jobs.py. Run the qmgr activation
   steps and both jobs.py invocations inside `chroot /srv/rocky8 /bin/bash`
   with /root/jobs.py as the script. Check the live MoM's PY digest.
   Drain, disable and stop the payload via /opt/pbs/libexec/pbs_init.d
   before powering off each guest. Discard the overlays after inspection.

These tests exercise the real guest kernel, systemd and controllers with
the EL8 PBS userspace. Rocky 9 and 10 use an in-guest chroot. Native EL9
and EL10 packaging, service installation and SELinux policy qualification
remain separate work. The PostgreSQL launch in the chroot is lab setup.

## 26.12.04-1.hardened.el8 job evidence

The EL8 server and devel RPMs were built from 5e1368d3. Verification
passed. The server RPM SHA-256 was
`6c5905477a2557f59e036b1629fdaf215af727560e9659eb075f2819b196b28a`.
The MoM hook matched the source on all three kernels with SHA-256
`60baba15ff143971c2a80fe7cda532839b2729a039b0dd7af155f21153be57a2`.
These are local test artifacts. Separate CI builds can have different
package digests.

* On 8.10, fresh installs on both hierarchies passed ordinary job and
  deletion checks with both hooks disabled. Returning the unified guest
  to disabled mode and stopping the delegation service allowed a CPU-only
  request without mem to finish with exit 0.
* On the original 8.10 hierarchy the v1 hook reserved 512 MiB, exposed
  5168 MiB, enforced a 64 MiB limit and removed the job groups. Requests
  for an unavailable GPU stayed queued in both request forms. An invalid
  devices.allow rule led to system hold. The lab configuration was reset.
* Earlier exploratory integration runs used the same PY on 26.12.03
  via qmgr import. The final tests use the shipped 26.12.04 site hook.
  A notify-based example service failed under enforcing EL8. The tested
  example uses Type=simple and explicit readiness checks. The EL8 payload
  in the two newer guests also required a readiness poll after background
  startup. We resumed from that check after the first qstat ran too early.

| Unified guest | PBS userspace | Concurrent cpusets and limits | Rerun, qdel and cleanup | 16 / 128 / 16 MiB exit codes | Missing mem |
|---|---|---|---|---|---|
| 8.10 | Native EL8 | Pass | Pass | 0 / 137 / 0 | System hold |
| 9.9 | EL8 chroot | Pass | Pass | 0 / 137 / 0 | System hold |
| 10.3 | EL8 chroot | Pass | Pass | 0 / 137 / 0 | System hold |

Each job requested one CPU and 64 MiB, except the intentional missing-mem
case. The running session was in cgroup.procs, its allowed CPU matched
the effective cpuset, cpu.max was `100000 100000`, memory.max was 67108864
and memory.swap.max was zero. Only the 128 MiB run reported oom_kill.
Rerun changed the session and incremented the attempt while the neighbor
kept its session and CPU. No job leaves remained.

On all three kernels a separate live job survived quick PBS server
shutdown and startup. The MoM PID, session, attempt 1, assigned CPU and
limits stayed the same. Deletion removed its leaf. This exercised server
restart only. MoM restart, VM reboot with live jobs, real device access
and physical GPU isolation remain unqualified. The VM runs used hardened.

## NVIDIA policy regression with two virtual character devices

The 26.12.05 development hook was imported into a fresh 26.12.04-1.hardened.el8
server and MoM in a Rocky 8.10 unified guest with SELinux enforcing. There
was no GPU passthrough or external network. The physical L40 test used
[the official v1 execution package](../../gpu/L40-RESULTS.md) separately.

To reproduce, add two `-serial null` backends after the existing serial
ports in a disposable VM launch, yielding ttyS2 and ttyS3. Use the startup
procedure above, wait for the node to be free before starting the first
test job, and keep the original v1 hook disabled. In the guest put the
development PY at /root/new.PY and copy jobs.py and devices.py to /root.
With the lab drained and its scheduler running, configure only this guest.

```bash
cd /root
qmgr -c 'create resource ngpus type=long,flag=nh'
sed -i '/^resources:/s/"[[:space:]]*$/,ngpus"/' /var/spool/pbs/sched_priv/sched_config
qmgr -c 'set node pbs-lab resources_available.ngpus=2'
kill -HUP "$(pgrep -xo pbs_sched)"
qmgr -c 'import hook pbs_cgroups_v2 application/x-python default /root/new.PY'
qmgr -c 'set hook pbs_cgroups_v2 enabled=true'
python3 -B devices.py
```

The fixture replaces only GPU discovery in a temporary guest copy. It
provides two synthetic UUIDs and two actual serial device numbers. First
the lab user must be able to open both devices outside the job. Inside
jobs the hook loads actual BPF programs and the kernel checks new opens.
The fixture restores the source hook after cleanup. Discard the VM after
testing because its scheduler configuration and serial permissions have
changed. No fixture is installed in the RPM.

| Guest check | Observed |
|---|---|
| Positive GPU request before opt-in | System hold |
| No device grant | Both opens denied with EPERM |
| Two grants | Both opens succeeded and both UUIDs reached the job |
| Two concurrent jobs | Each opened only its own serial device |
| Rerun | New PID and program ID, same grant, neighbor unchanged |
| Deletion | Empty leaf and grant directories |

Two issues found in the initial run were fixed and retested. The 4.18
kernel rejected a nonzero expected_attach_type at load time. The hook
specifies the device type on attach. The MoM also needed escaped commas
to preserve multiple UUIDs in a single environment value. A basic guest
job queued before the node was ready and finished after a fresh scheduling
cycle. These results do not establish NVIDIA driver or CUDA operation
under cgroups v2.

## Development parity suite

Run `python3 -B -m unittest discover packaging/tests/vm/v2` for offline
coverage, including the event comparison with v1, both shipped JSON
examples, resource defaults, NUMA and SMT placement, resize rollback,
accounting, orphan handling and synthetic MIC and MIG inventory.

Use the isolated two-vCPU Rocky 8.10 guest above with no external network
or GPUs and the two serial backends. Use the [updated event list and
configuration](../../../docs/CGROUPS-V2.md) and set the periodic frequency
to 15 seconds **in the guest only**. Copy jobs.py, devices.py, parity.py
and resize.py into /root, and the development hook into /root/new.PY.
Run the following in the guest after the PY and CF have reached the MoM.
The device test needs the ngpus resource configured as above.

```bash
cd /root
qmgr -c 'set hook pbs_cgroups_v2 freq=15'
python3 -Bu jobs.py
python3 -Bu parity.py
python3 -Bu devices.py
python3 -Bu resize.py
```

The last test dispatches synthetic resize events into the same hook with
a live worker and a separate test subtree. It does not ask a production
scheduler to change an allocation. The tests temporarily replace hook
configuration and use only disposable guests.

The Rocky 8.10 unified guest ran the development source imported into
26.12.04 EL8 PBS userspace. The following checks passed with SELinux
enforcing. The VM used virtual serial devices in place of NVIDIA cards.

| Check | Result |
| --- | --- |
| Concurrent jobs, rerun and deletion | Separate cpusets, unchanged neighbor and no residual groups |
| 16 / 128 / 16 MiB with 64 MiB hard limit | 0 / 137 with oom_kill / 0 |
| Missing memory without a default | System hold |
| Configured defaults | 96 MiB and 80000 / 100000 CPU quota |
| Suspend and resume | Unchanged session and group inode |
| Job-owner pbs_attach | New session joined the correct job leaf |
| Single-NUMA vnode | Job placed on pbs-lab[0], effective memory node 0 |
| Periodic reconciliation | Empty orphan removed, active job preserved |
| Device policy | 0, 2 and two concurrent single-device grants, rerun and cleanup |
| In-place resize | 1 / 2 / 1 CPUs, 64 / 96 / 64 MiB, overlapping request refused |

A separate startup configuration with publication enabled and 128 MiB
reserved reduced 3753644 KiB to 3622572 KiB. The delegated parent read
3709513728 bytes. With memsw enabled, a 128 MiB pvmem limit reached
RLIMIT_AS. A read-only rule for ttyS2 permitted reads, denied read/write
opens and kept ttyS3 inaccessible. These checks used zero swap. They
do not qualify swap pressure, other kernels or new RPMs.
