# Unified hierarchy lab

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
