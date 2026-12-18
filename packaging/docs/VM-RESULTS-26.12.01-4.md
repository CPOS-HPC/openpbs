# OpenPBS 26.12.01 release 4 on Rocky Linux 8.10

Test date was 18 December 2026. All times below are UTC. The two
release 4 builds used commit b0df8ae6 and an empty patch list. No
recovery optimization or PBS source change was made during testing.

Both profiles passed installation, mixed-version, upgrade and repeated
cold recovery. **Neither passed automatic rollback.** Official 23.06.06
reported an administratively offline node as free on all three restore
paths. Keep hardened as the default. Its measured median cold start was
6m 24s versus 6m 34.5s for compat, with similar peak memory.

## Inputs and method

The baseline was installed from the supplied Rocky 8.8 distribution of
OpenPBS 23.06.06-0 x86_64. The SHA-256 of the ZIP was
`a4800110f7369ff35f17b401026e119a097e407637e32c2f29a85ffbc80d58cc`.
The nine RPM hashes matched [the recorded reference](../rpm/rocky88.json).
The tests used its server, devel, execution and client RPMs directly.
The [earlier release 2 rehearsal](VM-RESULTS-26.12.01-2.md) used rebuilt
packages. No PBS database or installed package was reused from that run.

| Server RPM | SHA-256 |
|---|---|
| 23.06.06-0 | `2785dcdfaf9b22fde5b94e370792a0b15851d395e319cde000cee2179b0b09ab` |
| 26.12.01-4.hardened.el8 | `5d21050ef3aaba07a0085bc133201c573a31264d07e8ae312032655e7cfce4b1` |
| 26.12.01-4.compat.el8 | `6b8a93322a59195d9547029693a94f6c3ece35bd490555fae7df74d848ba2fc6` |

The clean image and QEMU inputs were verified before use. Each guest had
four emulated CPUs, 12 GiB RAM, a private 30 GiB virtual disk, Rocky
8.10 kernel 4.18.0-553.el8_10.x86_64 and enforcing SELinux. Server
databases used PostgreSQL 10.23. Guests checked the role RPMs and test
files from a read-only virtual disk before use. Only the mixed pairs
had Ethernet, each through its own Unix socket pair. No guest had a
default route, a host directory mount or access to a production cluster.

A real job ran on the official server. With PBS stopped, the lab inserted
220,001 synthetic finished jobs derived from this one successful job,
covering 365 daily timestamp buckets. The initial attempt to open the
private SQL file as postgres failed before insertion. The VM retried with
the same SQL on stdin and committed one insert. These rows model database
volume. They do not simulate 220,001 executions or accounting events.

The cold disk SHA-256 was
`d321d024fd83b073dc4bedea5524efec40537e4364f91624ca87eec31b75e2b7`.
Independent overlays used it for SQL inspection, original-version cold
restore and both upgrades. SQL showed 220,002 finished jobs including
the seed, and nd_state=1 with the administrative offline bit set. The
sorted synthetic ID fingerprint was `89ea0173aa45c22c14b89c77b955f4b3`
(MD5 for comparison). The full qselect check rejects duplicates and
out-of-range IDs. Samples cover hist1, hist365 and hist220001.

## Fresh installation, mixed peers and upgrade

Both new profiles passed the following checks.

* A fresh server plus devel installation completed job 0 with exit 0 and
  an accounting E record. Held job 1 was deleted. Running job 2 retained
  its session across a quick server restart with the same MoM and a new
  server PID. After deleting job 2, job 3 exited 0.
* A separate controller reported a free 23.06.06 MoM and then a free
  26.12.01 MoM after the execution RPM upgrade. Remote jobs 1 and 2
  executed on pbs-peer, returned 0 and had E records. Each controller
  preserved numeric-looking name 00123 as a JSON string.
* The standalone official client and upgraded client queried the new
  server, submitted held jobs and deleted them. The mixed pair used
  flatuid=True and UID 1000 on both guests. Mixed and running-job tests
  used short histories. Older servers with newer peers, site identity
  systems, MPI and production hooks are outside this matrix.
* RPM transaction tests and upgrades succeeded. The lab queue, 8,760-hour
  retention, disabled scheduling, offline node, held and queued jobs,
  held array with three queued children, afterok dependency, accounting
  record and byte-identical pbs.conf survived. Each server returned
  220,001 distinct synthetic IDs and accepted a new held job 6.pbs-lab.
  Separate read-only checkpoints were taken with PBS stopped.

## Database restore

Separate guests inspected the two stopped upgraded databases. Both
reported nd_state=1025 with the offline bit set. Each ran pg_dump and
pg_restore into a new database and compared all 220,008 rows of pbs.job
in ID order. Schema 1.5.0, node state and the full COPY stream SHA-256
matched within each source/restore pair. The two upgraded databases were
written independently. Their full hashes are not expected to be equal.

| Profile | Dump, restore and comparison | SHA-256 before and after |
|---|---:|---|
| hardened | 212 s | `a6b110e9da5066ea2f5f817d2496a1ad50aab9264b0b95dfcaa74cf8c9bc2232` |
| compat | 218 s | `dbc446a43376f66a63e9e19d4fee0af0dc9bd804273966956cd8d7365d97096e` |

Server tests booted physical checkpoint overlays. The logical restore
verified database contents without starting a server on that target.

## Timing method

Service readiness runs from immediately before systemctl start pbs through
a successful qstat -B and version check, using guest timestamps at one
second resolution. The transaction-inclusive measurement also covers
rpm --test, RPM replacement, systemd reload and configuration comparison.
It excludes OS boot. The population timer includes qselect, ID validation
and three sample reads. VmHWM measures the final server process at
verification, excluding PostgreSQL, the other daemons and any earlier
temporary server.

Both upgrades began from the same disk and launched together. A version
change on this combined server and MoM guest causes pbs_habitat to start
and stop a temporary server during the local-node check. Both history
loads count toward readiness. On upgrade the first server was ready at
11:56:53 for hardened and 11:56:55 for compat. The respective final
service instances in the lab accepted queries at 12:03:26 and 12:03:30.

The four cold starts per profile used independent overlays and two waves
of four guests. Wave one assigned host CPU sets 8–11 and 20–23 to
hardened and 12–15 and 16–19 to compat. Wave two reversed those assignments.
The guests shared a host with the rollback guests and, during wave one,
the logical restore guests on separate CPU sets. Cold means a stopped
guest and server. The host page cache was not flushed. The VM timing
is specific to QEMU TCG and this load. It cannot set a production recovery
objective or establish a statistically significant profile difference.

## Results and performance

| Measurement | hardened | compat |
|---|---:|---:|
| Fresh service start | 57 s | 57 s |
| First service start after upgrade | 788 s | 789 s |
| Upgrade including package transaction | 809.186 s | 811.902 s |
| Cold starts A, B, C, D | 383, 383, 393, 385 s | 397, 384, 392, 397 s |
| Cold start median | 384 s | 394.5 s |
| Cold start mean | 386 s | 392.5 s |
| Median server VmHWM on cold start | 2,578,402 KiB | 2,578,288 KiB |
| Median history population check | 4.820 s | 4.912 s |
| First service start after downgrade | 758 s | 797 s |
| Downgrade including package transaction | 779.513 s | 820.064 s |

The hardened median was 10.5 seconds (2.7%) shorter. The ranges overlap
and the difference in median server memory was 114 KiB. The data give
no performance reason to give up hardening. The downgrade timings each
measure one run of the same official 23.06.06 binaries on different
post-upgrade disks. Do not attribute the 39-second difference to release
4 compiler flags. Upgrade and logical restore were also single runs.

All eight restarts returned 220,001 distinct synthetic IDs with no invalid
entries. The scheduler reconnected, the node remained offline and job 6
was held. The array, dependency, queued job 5, original E record and
pbs.conf survived. After the node reset and explicit scheduling enable,
job 5 finished with exit 0. Stopped-database ID fingerprints matched.

## Rollback decision

**Both rollback paths failed the administrative offline check.** Keep
automatic rollback blocked. The lab measured the following states before
any node reset or scheduling enable.

| Path to official 23.06.06-0 | Stored nd_state | Observed node | History IDs | Held job 6 |
|---|---:|---|---:|---|
| Restore original cold snapshot | 1 | free (FAIL) | 220,001 | Created later |
| Downgrade hardened | 1025 | free (FAIL) | 220,001 | Preserved |
| Downgrade compat | 1025 | free (FAIL) | 220,001 | Preserved |

The original cold restore took 381 s. Its failure without any upgrade
shows that the newer package is not required to reproduce the symptom.
Both rpm --oldpackage transactions succeeded. Job states, the original
accounting record, configuration and ID fingerprint survived. All three
tests logged CHECK_FAILED before the isolated dispatch test. Only after
recording the failure did the lab reset the node and enable scheduling.
Job 5 then completed with exit 0. A final LAB_RC=0 indicates completion
of the remaining commands and does not override the failed assertion.

Both directions of version change logged a missing /usr/bin/pg_resetxlog
during the utility copy. Do not rely on this copy as a recovery backup.
Keep clients and scheduling disabled, reconcile node restrictions against
the pre-upgrade inventory and obtain review before reopening dispatch.
See the [rollback procedure](ROLLBACK.md).

## Evidence

All 23 disposable guests shut down. The private, ignored directory
artifacts/vm/release-4 contains the serial logs, measurements.csv, host
load samples, checksums, two replay media files, the shared stopped
baseline and two post-upgrade disks. See its README.md for replay steps.
Run `sha256sum -c SHA256SUMS` and `python3 validate.py` there. The validator
returns 2 for the three recorded offline failures. A Python assertion
exception indicates missing evidence or an unexpected result.
