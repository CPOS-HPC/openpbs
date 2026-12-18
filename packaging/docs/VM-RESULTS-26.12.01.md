# Rocky 8.10 VM rehearsal, 18 December 2026

**Keep production rollout on hold.** Fresh installation, the upgrade,
both peer versions and new-server recovery passed the tested cases.
Both 23.06.06 recovery paths lost the administrative offline flag.
Keep dispatch disabled during rollback and reconcile every node first.

This run tested the existing unsigned candidate. No recovery patch, schema
migration, production data, site credentials or cluster services were used.
The [runner](../tests/vm/README.md) describes how to repeat the scenarios.
The local evidence directory is `artifacts/vm`. Treat VM disks as private
because they contain guest credentials and can run a root serial console.

This report covers release 1. Release 2 changes packaging identity and was built separately.

## Environment and provenance

| Input | Verified value |
|---|---|
| Candidate | 26.12.01, original site-specific release 1, x86_64, build commit 5c652c4dfd1276e1434ab64fe537628fd4d704a8 |
| Baseline | 23.06.06-0 rebuilt locally from official v23.06.06, commit be361a18ef37652bece0811ec709f0fe4fc52710, upstream SPEC |
| Guest | Rocky Linux 8.10, 4.18.0-553.el8_10.x86_64, glibc 2.28-251.el8_10.2, systemd, enforcing SELinux |
| Datastore | PostgreSQL 10.23, schema 1.5.0, no PostgreSQL major-version change |
| Virtual hardware | QEMU 7.2 TCG, Nehalem, 4 vCPUs, 12 GiB RAM, 30 GiB virtual disk per guest |
| Transport | Read-only NoCloud and package ISOs, private serial FIFOs. Only the mixed pair has Ethernet, over an anonymous socket pair without a default route. |

The old packages do not establish the behavior of vendor-distributed
binaries. The initial offline transaction identified a missing libpciaccess
dependency. Its Rocky RPM passed signature and digest checks in each guest
before installation. The reusable offline repository includes it. An early
CPU emulation profile gave incorrect RSA verification results. Its test
disk was discarded and signature verification stayed enabled.

## Functional checks

* Fresh server plus devel passed an RPM test transaction and installation.
  A labjob submission named 00123 ran to exit 0 with a matching accounting
  E record. JSON preserved the name as a string. A held job was deleted.
* A separate fresh run waited for session_id after state R. Quick shutdown
  and the packaged startup script under systemd changed the server PID
  from 15109 to 15730. MoM PID 14906 and job 2 session 15227 survived.
  The scheduler reconnected. Job 2 was deleted and job 3 finished with exit
  0. This running-job check used a small history. A direct server start
  from the serial service failed under SELinux when pg_ctl tried to access
  the PBS spool. Do not disable SELinux to work around this failure.
* Server 26.12.01 reported each peer version and a free node. Jobs 1 and 2
  both printed pbs-peer and exited 0 on the old and new execution RPMs
  respectively. Submission initially returned Bad UID. Both guests used UID
  1000 for labjob and this isolated server used flatuid=True. Site identity
  and host trust policies need separate validation.
* Both standalone client versions queried the server, submitted held jobs
  and deleted them. On a role change a leftover PBS_START_MOM=1 caused both
  client postinstall scriptlets to fail despite RPM success. After moving
  the old execution configuration aside, clean client installation and
  client upgrade passed again with jobs 5 and 6. Check scriptlet output.

## History fixture

A normal 23.06.06 job finished with exit 0. A stopped, isolated copy of the
PBS datastore received 220,001 derived rows in one transaction. The fixture
uses 365 daily time buckets, distinct IDs 1000001 through 1220001 and
distinct names. It preserves many seed attributes, including paths and
resource usage. The database held 220,002 jobs in substate 92, counting the
seed. The initial sorted synthetic ID list had MD5
`89ea0173aa45c22c14b89c77b955f4b3` as a comparison fingerprint.
The SQL helper used a PostgreSQL data label, a private socket and peer
authentication with no TCP listener. The real accounting file contains
events from real submissions only. This does not simulate 220,001 separate
executions, unique users, custom hooks or a full accounting ingestion.

The stopped disk captured the full OS, role packages, configuration,
accounting, PBS_HOME and database. The original disk and both backing
images were checked by SHA-256 before reuse. The pre-upgrade snapshot
contains a held job, a held array with three subjobs, an afterok dependency,
a queued job, disabled scheduling and an offline node.

## Recovery observations

A separate guest read the pre-start database with PBS stopped. It confirmed
nd_state=1 for pbs-lab and 220,001 synthetic rows spanning 365 timestamps.
Cold restore into the original 23.06.06 packages reported the node as free.
This failed the offline-state check before any administrative reset. The
queue, held job, queued job, held array and three queued subjobs, dependency,
configuration and all synthetic IDs survived. After the check, enabling
dispatch in this disposable guest produced exit 0 for job 5. The stopped
database fingerprint still matched. Do not resume scheduling automatically
on the strength of a successful database restore.

The combined server and MoM configuration invokes a temporary server in
pbs_habitat when the PBS version marker changes. It checks the local node,
runs qterm, then the regular service starts. The first upgrade server
reported ready at 08:05:19 UTC and received a quick shutdown at 08:05:21.
The regular service launched another server at 08:05:35. This extra pass
is topology-dependent. The PG utility backup also logged a missing
/usr/bin/pg_resetxlog. Keep an independent cold backup and validate it.

### Upgrade result

The old server and devel RPMs upgraded in place. Both version indicators
read 26.12.01. The saved pbs.conf compared byte-for-byte, with SHA-256
`df119842c9063d9ed3ed303386bf4a1acd86d7ae9500d248cc14483240c17298`.
The accounting E record for job 0, the lab queue, history duration,
job states and dependencies survived. The upgraded server kept pbs-lab
offline. A read of the stopped upgraded database showed nd_state=1025
with the administrative offline bit set. The server accepted a new held
job named postupgrade, ID 6.pbs-lab, before the second cold checkpoint.
The subsequent restart and downgrade tests use separate children of
this same checkpoint.

Both original and upgraded servers returned exactly 220,001 distinct
synthetic IDs from qselect -x -s F. The range check detected no duplicates
or out-of-range values. qstat -xf returned hist1, hist365 and hist220001
with exit 0 at the start, oldest-day sample and end of the range.

### Independent logical restore

A disposable child of the stopped upgraded disk ran pg_dump in custom
format and pg_restore with exit-on-error into a new labrestore database.
Both databases reported schema 1.5.0, pbs-lab state 1025 and 220,008 job
rows. The complete text COPY streams of pbs.job, ordered by job ID under
the C collation, had the same SHA-256 digest
`12f0b51652d27c09cd9e19a1e5cf95492471d8ba3647283a2c971c539a030b61`.
The measured dump, restore and comparison took 212 seconds. This is a
table-level comparison. PBS service recovery was tested on physical
checkpoint children. The logical target was never substituted for the
live service database.

### Restart after upgrade

The new server retained all 220,001 synthetic IDs, the new held job 6,
the original active jobs, offline node, history settings, configuration
and accounting sample. Scheduler reconnection was logged at 08:19:23 UTC.
After the explicit lab-only node reset and scheduling enable, job 5
completed with exit 0. A subsequent stopped SQL check returned the same
synthetic ID fingerprint. The manual node-state difference between builds
is consistent with upstream change 9f779770 (#2609) in recov_node_cb,
which restores INUSE_NOAUTO_MASK. This observation does not isolate the
effect of that commit from the other upstream changes.

### RPM rollback result

**Partial failure.** The stopped 26.12.01 disk passed the test transaction
and the real rpm -U --oldpackage transaction for server and devel. The
service started, the version marker and tools reported 23.06.06 and the
scheduler connected. Configuration, the original E record, history IDs,
array states, dependency and the held job written by 26.12.01 survived.
The node was free despite the saved administrative offline bit. The tested
rollback is unsafe for automatic dispatch. Only after recording that
failure did the lab enable scheduling and complete job 5 with exit 0.

## Observed recovery times

| Path | Start UTC | qstat -B UTC | Elapsed | Server VmHWM in KiB | Node |
|---|---|---|---:|---:|---|
| 23.06.06 cold restore | 07:58:24 | 08:04:41 | 377 s | 2,567,956 | free, failed |
| 23.06.06 to 26.12.01 | 07:58:44 | 08:11:46 | 782 s | 2,578,416 | offline |
| 26.12.01 cold restart | 08:13:00 | 08:19:23 | 383 s | 2,578,568 | offline |
| 26.12.01 to 23.06.06 | 08:13:24 | 08:26:03 | 759 s | 2,567,872 | free, failed |

Times include systemctl start until a successful PBS query and version
checks. They exclude guest boot, RPM installation and the full ID scan.
Memory is the final server process high-water mark observed after recovery.
These are single samples with concurrent software-emulated guests.
They cannot establish a production recovery objective or a performance
difference between releases. The running-job and mixed-peer checks used
short histories. The large-history tests exercised cold paths.

## Local evidence map

See artifacts/vm/logs for replay.log and running.log (fresh installation),
controller.log and peer.log (cross-host tests), upgrade.log and inventory.log
(seed and pre-start state), restored.log, updated.log, recovered.log and
rolled.log (the four rows above), plus logical.log and dbcheck.log.
Early failures and retries are retained. The logs include an earlier
revision of the test scripts, so line numbers may differ. The current
runner checks the offline precondition and RPM scriptlet warnings.
The private lab directory contains QEMU, firmware, ISOs and read-only
checkpoints with SHA256SUMS. The old directory contains the baseline
binary roles, SRPM and SPEC. None of these binaries are tracked in Git.
