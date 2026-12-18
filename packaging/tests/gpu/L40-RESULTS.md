# Two L40 cards on the official 23.06.06 execution package

A PBS advance reservation on a Rocky 8.10 execution node covered two whole
NVIDIA L40 cards, four CPU slots and 8 GiB for up to 12 minutes. The node
ran kernel 4.18.0-553.200.1.el8_10.0.1, NVIDIA driver 580.196.07 and
openpbs-execution-23.06.06-0. The regular queue required a Qlist value the
node did not advertise. The initial queued request was withdrawn. The
scheduler confirmed the host-specific reservation. All device opens and
CUDA probes ran as the unprivileged owner of jobs inside that reservation.
The site's existing PBS hook supplied the per-job v1 devices groups. This
measures the installed site policy. No assertion is made that its hook
configuration matches the upstream defaults.

## Results

| Case | Physical card 0 | Physical card 1 | CUDA with the original environment or without the mask |
|---|---|---|---|
| No GPU requested | EPERM | EPERM | No device |
| Both GPUs requested | Allowed | Allowed | Both UUIDs |
| Concurrent A | EPERM | Allowed | Card 1 only |
| Concurrent B | Allowed | EPERM | Card 0 only |
| A after qrerun | EPERM | Allowed | Card 1 only |
| Replacement after deleting A | EPERM | Allowed | Card 1 only |
| CPU job after both cards released | EPERM | EPERM | No device |

The checks correlated the scheduler's allocation, devices.list rules,
CUDA_VISIBLE_DEVICES, direct opens (read, write and read/write) of
/dev/nvidia0 and /dev/nvidia1, and the driver API's physical UUIDs.
Each accessible device ran a single-thread CUDA kernel incrementing 41
to 42 in a 4096-byte allocation. Concurrent contexts overlapped for at
least 1.03 seconds. The two single-GPU requests first queued with an
explicit ngpus shortage while the dual-GPU job held both cards.

Each mask was tested in a fresh process. Specifying the unauthorized
UUID alone yielded no CUDA device. With both UUIDs forced, the observed
count was zero when the denied UUID came first and one when the assigned
UUID came first. The allowed UUID set never expanded. Environment filtering
alone cannot establish kernel enforcement.

Rerun increased A's attempt from one to two and changed its session.
B retained its session and assignment. Deleting A removed its devices
group before a new job reused its GPU. All five job groups disappeared.
Four jobs exited successfully and the intentionally deleted job finished
with PBS status 271. The reservation was released after approximately
two minutes. Both GPUs reported zero memory used and PBS reported zero
assigned GPUs and CPUs. Thirteen samples were checked. The server, MoM,
installed RPMs and hook configuration were left in place.

## Boundaries

The test did not restart a production daemon, alter the hierarchy or run
a second privileged cgroup manager. It used the temporary leaf created
by PBS for each job. The tests cover device access for new file opens,
not previously opened descriptors, privileged processes, IPC, MIG,
peer-to-peer DMA, or complete tenant isolation. The v2 inventory parser
recognized the same two physical UUIDs and device numbers in a read-only
check. Subsequent [hybrid tests](hybrid/README.md#physical-lifecycle-results)
exercised v2 device enforcement on the same hardware.
