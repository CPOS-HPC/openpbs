# Two-L40 hybrid device test

This test exercises the device filter from the 26.12.05 v2 hook in one
PBS job. The installed v1 hook continues to manage that job. A helper
attaches the v2 BPF programs to temporary child cgroups in a private
mount namespace. Only the job's test workers enter these groups.
The test does not install a hook, reconfigure PBS or move v1 controllers.

**Host-visible effect** — On the tested Rocky Linux 8.10 kernel, the
first cgroup2 mount added a `0::/` row to `/proc/1/cgroup`. The row
remained after unmount and may persist until reboot. Check consumers of
`/proc/PID/cgroup` first. Skip this test if they require v1-only output.
The mount namespace isolates mount paths, while the hierarchy is shared
by the kernel.

## Operator procedure

Use a trusted checkout on an idle execution node with two idle L40s,
the NVIDIA driver and UVM loaded, no mounted cgroup2 hierarchy, and
permission to reserve both cards. The PBS client tools must be in
`/opt/pbs/bin`. This test expects the v1 devices path under
`pbs_jobs.service/jobid` and a PBS assignment of two physical UUIDs.
Review [run.py](run.py), [privileged.py](privileged.py), [probe.py](probe.py)
and the [pinned hook](../../../../src/hooks/cgroups/pbs_cgroups_v2.PY)
before authorizing sudo. The hash checks protect against version drift.
Use a trusted job owner and an interactive terminal.

For a **new run**, from the checkout root as the ordinary PBS user,
set `NODE` to the intended short hostname and run the following once.

```sh
/usr/bin/python3 -ISBu packaging/tests/gpu/hybrid/run.py --node "${NODE:?}" --accept-v2-visibility
```

This validates sudo interactively, creates an eight-minute shared PBS
reservation for four CPUs, 8 GiB and two GPUs, and runs the helper via
sudo after the baseline. Never run the controller or probe as root.

For separate staging, start the same controller with `--stage` in place
of `--accept-v2-visibility`. Staging creates the reservation without sudo.
While that controller is waiting at `BASELINE OK`, run the operator
command above in a second terminal under the same account and checkout
within 155 seconds. Once the controller exits, the operator command
would create another reservation.

## Observations

The physical run on Rocky Linux 8.10 with OpenPBS execution 23.06.06
passed all rows. The helper checked the attached program ID and v1
membership for each filtered worker.

| Worker | Permitted NVIDIA minors | Verification |
| --- | --- | --- |
| Baseline and final control | 0, 1 | Both UUIDs accessible without a v2 filter |
| Deny | None | Both device opens denied and no CUDA device |
| Left and right | 0 and 1 respectively | Concurrent CUDA contexts, peer access denied |
| Both | 0, 1 | CUDA computation on each GPU |
| Reuse | 0 | Fresh process can use GPU 0 and cannot open GPU 1 |

Each worker checks read, write and read/write opens and requires
`EPERM` for denied devices. The CUDA checks compare physical UUIDs and
verify a kernel result of 42 from input 41. Unsetting the CUDA mask,
requesting foreign UUIDs or listing both orders cannot expand access.
This covers new device opens within one allocation. Separate PBS jobs,
the unified v2 hook lifecycle, inherited descriptors and CUDA IPC require
other tests.

Check `artifacts/gpu/hybrid/test-*/` for `probe.log`, `helper.log`,
`released` and `PASS`. Keep the ticket private. If interrupted, check
the specific reservation and job with `pbs_rstat` and `qstat -xf`,
inspect the helper's cleanup message and verify host mount state.
Do not remove unrelated jobs, cgroups or mounts.
