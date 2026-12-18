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

## Independent job lifecycle

Use [lifecycle.py](lifecycle.py) instead of the single-job controller
for this test. The same node requirements and host visibility warning
apply. Review [manager.py](manager.py) and [jobs.py](jobs.py) as well.
Run both commands as the same regular user in separate terminals from
the checkout root. Set `NODE` to the intended short hostname in each.
The controller needs PBS reservation, user hold/release, rerun, delete
and completed job history access for its own jobs.

```sh
/usr/bin/python3 -ISBu packaging/tests/gpu/hybrid/lifecycle.py --node "${NODE:?}" --stage
```

After `BASELINE OK`, start the interactive operator within four minutes.
Only this step invokes sudo. It requires an existing reservation and
cannot submit new jobs.

```sh
/usr/bin/python3 -ISBu packaging/tests/gpu/hybrid/lifecycle.py --node "${NODE:?}" --operate
```

The controller requests a twelve-minute shared reservation. A and B
each request two CPUs, 4 GiB and one GPU. C stays on user hold until
A has been deleted. All jobs run as the same ordinary user. A and B
first exercise the v1 grant. Each then runs a separate deny-all GPU
probe and its child under v2. Denial of the v1-allowed minor isolates
the effect of the v2 filter. The main processes enter separate v2
groups and repeat device and CUDA checks including fresh descendants.

The helper uses the hook's assign, grant, program_id and remove functions
with a private grant directory. It starts the job assigned minor 0 first
so that the hook's first-free allocation agrees with v1. A mismatch
stops the test. The helper monitors populated groups, tests the refusal
to remove a busy group and releases empty groups. It checks that the
new program IDs disappear after teardown.

The controller reruns A, deletes its second attempt, releases C to reuse
that GPU and signals C to exit with status 33 during computation. B keeps
one CUDA context throughout, increments one device value every 250 ms
and exits normally. The controller checks B's process, PBS session,
attempt count and counter at each transition. Expect A to end with PBS
deletion status 271 and B to return 0.

Use the private `artifacts/gpu/hybrid/life-*/` directory for the logs,
job snapshots, heartbeat samples and final `PASS` marker. A helper
success alone does not establish that PBS released the reservation.
The test exercises the GPU component under an external manager. The
installed v1 hook handles PBS events. Processes outside the test payload
and the full unified v2 MoM event lifecycle remain outside this test.

## Physical lifecycle results

On Rocky Linux 8.10 with OpenPBS execution 23.06.06, an initial staging
attempt stopped before sudo because PBS had not reported session IDs
yet. The controller now waits for the MoM update. After release of that
reservation the following run passed.

| Process | L40 minor | Overlap with B | Outcome |
| --- | --- | --- | --- |
| A, first attempt | 1 | 2.284 s | Rerun, old group and grant removed |
| A, second attempt | 1 | 2.536 s | New session, inode and program, deleted with status 271 |
| C, replacement | 1 | 2.282 s | Reused A's card, deliberate exit 33 with a live context |
| B | 0 | Entire sequence | One session and process, normal exit 0 |

Both jobs passed the negative controls on their own v1-allowed GPU.
Fresh child processes inherited the expected v2 memberships and device
permissions. B returned 217 consecutive CUDA results from 42 through
258 over 54.790 seconds. The largest interval between samples was
0.258 seconds with a requested sleep of 0.250 seconds. Overlap uses
the first and last synchronized CUDA samples from each process.

The helper verified that all six BPF program IDs were gone and removed
the temporary grant directory, groups and mount. After PBS released
the reservation, neither card had allocated memory and PBS reported
zero assigned CPUs and GPUs. The pre-existing `0::/` row remained.
