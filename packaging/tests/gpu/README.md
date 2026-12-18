# Cgroups v1 isolation checks

See the [two-L40 reservation results](L40-RESULTS.md) for the installed 23.06.06 execution node.

## Reproduced without GPU hardware

Start a fresh [isolated Rocky 8.10 guest](../vm/README.md) with the new
server and local MoM. Use the shipped hook from the RPM. After
`scenario.sh install new` and `scenario.sh jobs`, run as guest root:

```sh
bash /lab/cgroups.sh configure
python3 -B /lab/memory.py
python3 -B /lab/faults.py
```

The guest has no external network, swap or accelerator. These destructive
test settings belong only in this disposable guest. The setup enables
the installed cgroups hook, memory and devices controllers, reserves
512 MiB, disables GPU discovery and leaves virtual address limit handling
to the lab. The fault test resets the deliberately invalid device rule.
Discard the overlay after testing. Do not apply this configuration to a
GPU host.

Observed on Rocky Linux 8.10, kernel 4.18.0-553.el8_10.x86_64, SELinux
enforcing, cgroups v1 and the hardened server RPMs identified in the
[26.12.02](../../docs/VM-RESULTS-26.12.02-1.md) and
[26.12.03](../../docs/VM-RESULTS-26.12.03-1.md) VM results:

- The memory parent limit equaled MemTotal minus 512 MiB. With 12,010,660
  KiB visible the scheduler reported 11,216 MiB, accounting for the
  hook's extra 1 MiB jitter allowance and rounding.
- Each payload first verified the actual 64 MiB job cgroup limit. A 16 MiB
  allocation exited 0, 128 MiB exited 137 with a MoM memory-limit event,
  and a subsequent 16 MiB allocation exited 0. Both job cgroups disappeared
  after each attempt. Exit 137 on its own is insufficient evidence.
- With zero ngpus, both `select=1:ncpus=1:ngpus=1` and `ngpus=1` queued
  with an explicit resource shortage. The scripts pass the requests
  unchanged to qsub. With an invalid devices.allow rule the hook reported
  CgroupLimitError and PBS applied a system hold instead. No raw job
  environment, kernel log, credential or snapshot is needed in the report.

## Real hardware gate

Run the offline validator anywhere in a checkout with PTL dependencies:

```sh
PYTHONPATH=test/fw python3 -B packaging/tests/gpu/test_policy.py
python3 -B packaging/tests/gpu/test_hook.py
```

Only run the following smoke test on a dedicated, idle, single-host PBS
lab as root. **It terminates and restarts the local server**, reruns a job
and deletes its own test jobs on failure. Isolate the host from other
submitters. Require the local server, scheduler, MoM and comm daemons,
the standard /opt/pbs and /var/spool/pbs paths, a lab queue, job history,
a labjob account with /home/labjob and two schedulable CPUs. The enabled
pbs_cgroups hook must use the pbs_jobs prefix, devices controller, GPU
discovery and a reviewed restrictive allow list. Expose ngpus as a
consumable host resource in the scheduler. Require at least two distinct
non-MIG NVIDIA GPUs, matching nvidia-smi and libcuda.so.1, device node
permissions for labjob, and no unrelated workload. Do not use the
GPU-free fixture above. Use the standard local /etc/pbs.conf without a
failover pair or PBS routing overrides. The script checks for unrelated
jobs again before the restart. The environment gate is explicit opt-in.

```sh
OPENPBS_GPU_LAB="$(hostname)" OPENPBS_GPU_LEGACY=1 PYTHONPATH=test/fw \
    python3 -B packaging/tests/gpu/smoke.py
```

Omit OPENPBS_GPU_LEGACY only on sites that do not support legacy requests.
The script reports that case as skipped. Compare the hook's per-job
device_names against the inventory, actual devices.list rights, successful
opens in the job, CUDA_VISIBLE_DEVICES and the [CUDA driver device
UUIDs](https://docs.nvidia.com/cuda/cuda-driver-api/cuda_driver_api/group__CUDA__DEVICE.html).
It checks CPU-only, two GPUs, two overlapping single-GPU grants, restart,
rerun, cleanup of policy and hook state, then a final CPU-only job.
Preserve failures. In particular, a broad allow rule is a test failure.
Record the driver, kernel, RPM hashes and test result when running the gate.

For external telemetry retain the server identity, full job ID, submission
epoch, run_count, host and assigned GPU UUIDs at each attempt. Never use
the CUDA ordinal as a stable identity. The hook's transient file is keyed
only by job ID. Read it during that attempt and keep sampling and storage
outside PBS. The [reservation results](L40-RESULTS.md) cover whole GPUs
on a v1 execution node. Physical v2, MIG and multi-host GPU allocations
remain unqualified.

### Pending hardware evidence

- [ ] Record the exact RPM hashes, kernel, driver, request support and
  controller configuration on an approved, isolated physical host.
- [x] Compare visible and opened devices, CUDA UUIDs and cgroup access
  for CPU-only, one-GPU, multi-GPU and concurrent jobs.
- [ ] Recheck after restart and rerun, verify the neighboring job stayed
  isolated and confirm removal of each grant before reusing the devices.
