# OpenPBS 26.12.01-2.el8 VM rehearsal

Tested on 18 December 2026 with the release 2 x86_64 RPMs built from
7d87af7a308293544fcbcb4dec7c68d16ac0b19e. No recovery patch was applied.
The previous [release 1 run](VM-RESULTS-26.12.01.md) has separate evidence.

Fresh installation, mixed peers, upgrade and release 2 restart passed.
**Automatic rollback remains blocked.** Both 23.06.06 recovery paths lost
the administrative offline flag despite preserving the job history.

## Inputs and isolation

The baseline was 23.06.06-0 rebuilt from official v23.06.06 and its SPEC,
not vendor-distributed binaries. The 23.06.06 cold checkpoint and its
backing disks were verified against the original checksums. The release 2
build manifest, RPM digests, baseline RPMs and lab media were verified.
A separate read-only virtual disk supplied the exact test inputs. Each
guest checked the RPMs and scripts by SHA-256 before mounting them over
the archived media. The server RPM digest was
`f030b1649e6483d9fbadc6373d52956e856cb43fb040ed234f8c3ae93afceb00`.

Guests ran Rocky Linux 8.10, kernel 4.18.0-553.el8_10.x86_64, enforcing
SELinux and PostgreSQL 10.23. Each guest had four emulated CPUs, 12 GiB
RAM and its own 30 GiB virtual disk. Only the mixed pair had Ethernet,
over a private Unix socket pair with no default route. No host directory
was mounted. No production PBS service, credential or job data was used.

The original stopped server fixture was reused for a controlled comparison.
An independent guest verified the administrative offline bit in the
database before PBS startup. The dataset contained 220,001 synthetic
finished jobs across 365 daily timestamp buckets plus the real successful
seed. The rows were derived from a single completed job and share many
attributes. They do not represent 220,001 executions or accounting events.
The reference sorted-ID fingerprint is `89ea0173aa45c22c14b89c77b955f4b3`
(MD5 for comparison). All four inventory checks use the same 1000001–1220001
range and reject duplicates. Sample checks cover hist1, hist365 and hist220001.

## Fresh and mixed guests

| Test | Observation | Result |
|---|---|---|
| Fresh server and devel | Clean guest, service startup, job 0 exit 0 and E record, deletion of held job 1 | PASS |
| Quick server restart | Job 2 stayed running with session 15262, same MoM PID and changed server PID. After deletion, job 3 exited 0. | PASS |
| 23.06.06 MoM | Controller reported 23.06.06 and free. Job 1 ran on pbs-peer and exited 0. | PASS |
| 26.12.01 MoM | Upgraded execution RPM reported by controller as 26.12.01 and free. Job 2 ran on pbs-peer and exited 0. | PASS |
| Standalone 23.06.06 client | Server query, held job 3, query and deletion | PASS |
| Standalone 26.12.01 client | Server query, held job 4, query and deletion | PASS |
| JSON | Controller job 0 preserved the string 00123 and state H | PASS |

The controller used flatuid=True and labjob UID 1000 on both guests.
A peer-side preflight returned 1 because its pbsnodes output omitted
the MoM version. The controller exposed the version for each free node.
Both actual execution tests and both standalone client tests completed.
The mixed pair and running-job test used short histories. These tests do
not qualify site authentication, interactive sessions, MPI or site hooks.

## Large-history upgrade and storage

The pre-start inventory showed nd_state=1. A separate guest started from
that disk and upgraded the installed server and devel packages in place.
The RPM test and actual transaction passed. The package query returned
26.12.01-2.el8 for both roles and the server version marker read 26.12.01.
The lab queue, 8,760-hour retention, scheduling=False, original E record,
held job, queued job, held array with three queued children and afterok
dependency were retained. The node stayed offline. All 220,001 synthetic
IDs were returned without duplicates. The saved pbs.conf was unchanged
with SHA-256 `df119842c9063d9ed3ed303386bf4a1acd86d7ae9500d248cc14483240c17298`.

Release 2 accepted a new held job named postupgrade, 6.pbs-lab. The
stopped disk was hashed and made read-only. Three independent overlays
of this disk exercised cold restart, RPM downgrade and logical restore.
Before any of these startups, the SQL inspection found nd_state=1025,
including the administrative offline bit. The archived overlay is
artifacts/vm/lab/releasetwo.qcow2. It depends on upgrade, golden and base.

The logical test used pg_dump and pg_restore into a new database on the
isolated guest. Both databases returned 220,008 rows, schema 1.5.0 and
nd_state=1025. The SHA-256 of the complete ordered pbs.job text COPY
stream was identical on both sides,
`cab7b9c605c4c7055d1fa0a80fe135755fd5e7a2a42f63019c15b68d011ad079`.
Dump, restore and comparison took 209 seconds. This checks the job table
in full. Service startup used physical overlays, not the logical target.

## Service recovery and rollback

Times run from immediately before systemctl start pbs to a successful
qstat -B and version check. They exclude guest boot and RPM transactions.
VmHWM is the final server process high-water mark at verification. QEMU
TCG guests shared host resources. These single observations cannot set
a production recovery objective.

| Starting point and action | UTC start to query | Elapsed | VmHWM (KiB) | Node before dispatch |
|---|---|---:|---:|---|
| Original cold disk, start 23.06.06 | 08:59:21–09:05:35 | 6m 14s | 2,568,060 | free (FAIL) |
| Upgrade to 26.12.01-2.el8 | 08:59:42–09:12:40 | 12m 58s | 2,578,380 | offline (PASS) |
| Restart 26.12.01-2.el8 | 09:13:56–09:20:29 | 6m 33s | 2,578,416 | offline (PASS) |
| Downgrade release 2 to 23.06.06 | 09:14:17–09:26:51 | 12m 34s | 2,568,000 | free (FAIL) |

Both version changes triggered two server starts with the local MoM.
The first server was ready at 09:06:12 on upgrade and 09:20:34 on
downgrade. The pbs_habitat local-node check starts and stops a temporary
server. The table includes the second load and scheduler reconnection.
Both version changes logged a failure to copy /usr/bin/pg_resetxlog.
Do not rely on that utility backup. The independent database restore
above passed.

Release 2 restarted with the offline flag intact. The older RPMs passed
the transaction test and installed with --oldpackage. Both the restart
and downgrade read 6.pbs-lab in state H. All four guests retained the
queue, job states, array, dependency, original accounting record and
pbs.conf. Each returned 220,001 distinct synthetic IDs with zero invalid
entries. The stopped database in each case matched the ID fingerprint.

**Rollback failed the node-state check.** Both 23.06.06 boots reported
free while scheduling was still disabled. This also occurred without
any intervening upgrade on the original cold disk. The test establishes
the observed behavior on this baseline without assigning a root cause.
The runner recorded CHECK_FAILED and continued in isolation. Its final
exit status only confirms completion. After the inventory check, the
lab explicitly reset the node and enabled scheduling on the two old
guests and the release 2 restart guest. Job 5 exited 0 in each case.

Keep scheduling disabled and client access closed during rollback.
Compare every node with the pre-upgrade inventory, reapply missing
restrictions and verify them before allowing dispatch. See the
[rollback procedure](ROLLBACK.md). The production gate remains open.

## Local evidence

The ignored directory artifacts/vm/release-2 contains logs for nine
guests, the replay instructions and media under runner, the build
manifest, checksums and validate.py. The validator checks for the two
recorded offline failures as well as the successful cases. Run
`sha256sum -c SHA256SUMS` and `python3 validate.py` from that directory.
