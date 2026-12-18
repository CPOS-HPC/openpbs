# Cgroups v1 and v2 feature comparison

The reference is the repository's [v1 hook](../../src/hooks/cgroups/pbs_cgroups.PY),
[configuration](../../src/hooks/cgroups/pbs_cgroups.CF) and
[event list](../../src/hooks/cgroups/pbs_cgroups.HK). This compares
the [development v2 hook](../../src/hooks/cgroups/pbs_cgroups_v2.PY)
with the shipped v1 behavior. Matching events alone does not establish
production equivalence. Both hooks ship disabled. Follow the
[drained lab procedure](CGROUPS-V2.md) and enable just one.

## Event coverage

| PBS event | v2 action | Coverage and limits |
| --- | --- | --- |
| exechost_startup | Validate delegation and device inventory, apply configured reserves and optionally publish capacity | Natural and single-NUMA vnode publication tested in a VM. Multiple sockets remain to test |
| exechost_periodic | Update usage and reconcile absent jobs after job_setup_timeout | Empty orphan and active neighbor tested. A local .JB record vetoes deletion |
| execjob_begin | Sum local chunks, select CPUs and memory nodes, write limits and accelerator grants | VM concurrency, missing resources, device denial and reuse |
| execjob_launch | Recheck limits and grants, migrate the starter, set device environment and optional RLIMIT_AS | VM including pvmem and synthetic accelerator UUIDs |
| execjob_attach | Validate owner and session, omit peers in another managed job | VM pbs_attach as job owner, offline owner mismatch |
| execjob_resize | Recompute CPU, NUMA, memory, swap and hugepage controls in place with rollback on write/readback errors | Synthetic event on live VM tasks. Below-current memory requests fail. Device count changes require an empty group |
| execjob_postsuspend | Leave resource ownership intact after PBS suspension | VM |
| execjob_preresume | Revalidate the original limits, device inventory, inode and program | VM suspend/resume and offline grant checks |
| execjob_epilogue | Sample usage and report limit diagnostics | VM OOM check. Stderr writes are limited to ordinary MoM spool files |
| execjob_end / execjob_abort | Remove empty group, device state and auxiliary environment | VM completion, rerun and deletion. Abort and optional termination tested offline |

The v1 source also handles queuejob and modifyjob when explicitly
registered. Neither stock HK subscribes to them. To use server-side
mem/vmem/cgswap completion, first define the cgswap size resource, enable
memsw and manage_cgswap, then add those events in the drained lab.
Specify two of the three sizes per chunk. Validate local resource flags
and scheduler behavior before use.

## Configuration and controller mapping

Use the [v2 CF](../../src/hooks/cgroups/pbs_cgroups_v2.CF) as the starting
point. Both example CFs are accepted by the parser. Copy only reviewed
site settings. The service name, controller defaults, GPU mode and
device allow rules need particular attention.

| v1 capability | v2 implementation and migration notes |
| --- | --- |
| Prefix, service and lock | cgroup_prefix selects an existing delegated system.slice service and private /run grant directory. The default is pbsjobsv2. The service directory lock serializes changes. Provision delegation outside the hook |
| Host filtering | enabled, run_only_on_hosts, exclude_hosts, exclude_vntypes, per-controller exclusions and the local mom_priv/vntype file. Drain before changing selection |
| CPU shares and bandwidth | cpu.weight uses 100 per logical CPU, bounded to 1–10000. cpu.max supports cfs_period_us, cfs_quota_fudge_factor, enforce_per_period_quota and zero CPU fractions. Zero-CPU jobs require explicit allow_zero_cpus and share the parent effective mask |
| cpuset and placement | exclude_cpus, use_hyperthreads, ncpus_are_cores, mem_fences, load_balanced, load_packed and job_balanced. Local natural chunks and host[index] chunks are handled separately. Exclude sibling threads explicitly if the site requires whole-core isolation |
| Capacity | publish_resources opts into natural vnode updates. vnode_per_numa_node opts into per-NUMA publication and assignment. Reserve settings apply at startup. A lower existing ancestor cap wins. Recreate the drained service to release an earlier lower cap |
| Memory and swap | memory.max sets the hard ceiling. soft_limit maps to memory.high. memory.swap.max budgets swap separately. For a hard physical limit, the swap allowance is vmem minus mem. This cannot reproduce a flexible combined memory+swap ceiling. Default, enforce_default, exclhost_ignore_default, reserve_amount, reserve_percent and vnode_hidden_mb are supported |
| Process virtual memory | With memsw and manage_rlimit_as, set RLIMIT_AS from pvmem or use infinity if omitted. The optional manage_cgswap setting publishes swap capacity when publication is enabled |
| Huge pages | hugetlb uses the default hugepage size from /proc/meminfo. Delegate hugetlb and add +hugetlb to the example service before enabling it. Define hpmem on the server. Per-size max, current and failure counters require kernel support |
| Accounting | cpu.stat usage_usec, walltime and cpupercent, memory.current, memory.peak if available, simultaneous memory and swap samples, hugepage usage, memory.events, swap and hugetlb events, diag_messages and job logs. Without peak files short bursts between samples may be missed |
| Device control | A pinned GPU inventory independently enables filtering. Alternatively enable devices and discover_gpus for automatic NVIDIA discovery. The latter needs live NVIDIA validation. Devices-only mode can filter other character and block devices. Rules support strings such as c 4:66 r and device tuples. Standard job devices remain accessible. Grant-controlled majors override wildcard rules. Avoid broad allow rules |
| MIG and MIC | opt-in NVIDIA discovery matches MIG XML instance IDs, nvidia-smi -L UUIDs and proc capability minors. Each GI owns its CIs. MIC discovery uses /dev/micN. Launch and aux files carry CUDA_VISIBLE_DEVICES, CUDA_DEVICE_ORDER and OFFLOAD_DEVICES. Only synthetic MIG and MIC inventories have been tested |
| Recovery | A busy orphan retains its grant and triggers an offline request. online_offlined_nodes can clear only an unchanged hook marker after online_nodes_min_delay. Administrator comments are preserved. Validate server state handling and MoM restart separately |
| Task termination | kill_on_end defaults to false. When explicitly enabled, only end/abort may use cgroup.kill and wait up to kill_timeout seconds. Missing kernel support fails closed. Periodic snapshots never authorize a kill |

## Remaining differences

* Linux v2 lacks direct equivalents of v1 per-group swappiness,
  cpuset.memory_spread_page and cpuset.mem_hardwall. The parser rejects
  these settings when unsupported. Memory fences restrict memory nodes.
  See the [kernel controller interfaces](https://docs.kernel.org/admin-guide/cgroup-v2.html).
* The hook cannot revoke already open GPU descriptors. Drain before
  changing a live accelerator assignment. Dynamic GPU reassignment,
  inherited file descriptors, CUDA IPC and complete tenant isolation
  remain outside the qualification.
* The v1 file also contains placeholder controller defaults without
  job limit handlers. v2 rejects unknown settings, including controller
  stubs and v1-specific daemon, command and lock overrides.
* The [two-L40 measurements](../tests/gpu/hybrid/README.md) predate
  this expansion. The new version needs dedicated unified GPU hardware,
  multi-host resize, server-side cgswap, MoM restart, multi-NUMA,
  real swap/hugetlb pressure and site offline/online qualification.
  The v2 hook remains an opt-in lab deployment.
