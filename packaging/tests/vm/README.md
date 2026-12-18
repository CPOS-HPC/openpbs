# Offline Rocky 8.10 VM lab

Run the host commands as an unprivileged user in a new private directory
(mode 0700). Set LAB to the absolute path of this directory of scripts in
the checkout. Guest commands run as root through a local serial FIFO.
Anyone who can write the FIFO has guest root access. Do not expose it.
Never run the guest scripts directly on a host or use real cluster data.

## Inputs

* Place the official Rocky 8 GenericCloud x86_64 image at base.qcow2.
  Verify its SHA-256 against the release checksum before use. The image
  used here has digest e56066c58606191e96184de9a9183a3af33c59bcbd8740d8b10ca054a7a89c14.
* Provide QEMU 7.2 x86_64 system emulation and qemu-img in qbuild and
  the matching firmware in qemu-7.2.0/pc-bios. Use Python 3.12 with
  pycdlib installed into py via pip --target. The host needs no hypervisor
  privileges or host PBS services.
* In media/old and media/new put the four role RPMs for each version.
  Verify their digests before creating the ISO. Use one build per directory.
  Put the Rocky and EPEL 8 public keys in media with the filenames in
  provision.sh. Populate media/repo with signed x86_64 and noarch RPMs
  for the package list in provision.sh and all dependencies using
  dnf download --resolve --alldeps on a matching Rocky 8.10 build host
  with PostgreSQL 10.23. Check signatures and run createrepo_c media/repo.
* Allow 12 GiB and four virtual CPUs per concurrent guest. Use a local
  filesystem with sufficient space for the overlays. Preserve each parent
  with its children. Never start or modify a parent while a child is in use.

## Control

Run the following from the private directory. The launch command creates
a new overlay and refuses to reuse an existing disk. Wait for LAB_READY
in NAME.log before sending a command. Inspect NAME.boot and NAME.err on
boot failure. After each command wait for a new LAB_RC=0 before proceeding.
The send helper queues a line and does not wait for completion.

```bash
bash "$LAB/media.sh"
bash "$LAB/launch.sh" golden base &
"$LAB/send" golden 'bash /lab/provision.sh'
"$LAB/send" golden 'sync; systemctl poweroff'
wait
chmod 400 golden.qcow2
bash "$LAB/launch.sh" fresh golden &
bash "$LAB/launch.sh" upgrade golden &
python3 "$LAB/pair.py" &
```

Only the two guests started by pair.py have Ethernet devices. Their
link is an anonymous Unix socket pair, with no host interface, bridge,
NAT, gateway, DNS server or forwarded port. All other guests have only
loopback. No host directories are mounted. The ISO drives are read-only.
Use a new lab directory for each run. Never regenerate the ISOs in use.

## Test order

Each row lists guest commands to send separately. Prefix the scenario names
with `bash /lab/scenario.sh`. Before proceeding check the PASS line, the
return code and the RPM output for scriptlet warnings. A scriptlet warning
can occur with a successful RPM return code.

| Guest | Actions in order |
|---|---|
| fresh | `install new`, `jobs`, `running`, `stop` |
| controller | `bash /lab/mixed.sh controller` |
| peer | `bash /lab/mixed.sh old`, then `bash /lab/mixed.sh submit` once the peer is free. Repeat with new and submit. Finish with `bash /lab/client.sh old` and `bash /lab/client.sh new`. |
| upgrade | `install old`, `jobs`, `workload`, `stop`, then `systemctl disable pbs` and `bash /lab/db.sh seed` |
| restored | From the powered-off upgrade disk, run `start`, `check`, `population`, `bash /lab/verify.sh baseline`, `run` and `stop`. |
| updated | From the same powered-off upgrade disk, run `up`, `check`, `population`, `bash /lab/verify.sh write`, `stop` and `systemctl disable pbs`. |
| rolled | From the powered-off updated disk, run `down`, `check`, `population`, `bash /lab/verify.sh read`, `run` and `stop`. |
| recovered | From the powered-off updated disk, run `start`, `check`, `population`, `bash /lab/verify.sh read`, `run` and `stop`. |

The `up` and `down` actions first run `bash /lab/db.sh preflight` with
PBS stopped. The preflight rejects an incompatible data directory before
starting PostgreSQL, then checks the running engine, hstore and exactly one
schema version row in a read-only transaction. This release lab qualifies
PostgreSQL 10.23 and PBS schema 1.5.0 only. Other combinations require
their own rehearsal before expanding the matrix. The preflight exits
before the RPM transaction on failure. It also runs before seeding and
on both sides of logical restore. Regenerate lab media after changes.

After each stop, use `bash /lab/db.sh inspect` for an independent SQL
inventory on guests with synthetic history. The helper assigns the PostgreSQL
data label in this lab, starts PostgreSQL with a private Unix socket and
peer authentication, and stops the instance on exit. Seeding requires a
small, quiescent PBS database with a successful job in queue lab.
Never use this fixture to create real jobs. Rows duplicate many fields of
the seed, including execution and output details. They do not generate
accounting entries or recreate a production workload distribution.

Send `sync && systemctl poweroff` after each guest's last step. Wait for
QEMU exit before hashing or making a parent read-only. Use the same launch
command with the two names, for example `bash "$LAB/launch.sh" updated upgrade &`.
Do not boot the original checkpoint itself. Keep the original paths and
verify hashes before restoring. The two mixed guests need no descendants.

## Retained local lab

The December rehearsal left a private, ignored `artifacts/vm/lab` directory
on the original workstation. A Git clone alone does not include it.
Use the corrected `clean` disk for new installations or mixed peers.
Keep `golden` in place because the seeded `upgrade` disk depends on it.
The original installation of libpciaccess is already present in the
seeded disk. The example below creates only a disposable child.

```bash
LAB=$PWD/packaging/tests/vm
cd artifacts/vm/lab
sha256sum -c SHA256SUMS
bash "$LAB/launch.sh" rehearsal upgrade &
# Wait for LAB_READY in rehearsal.log
"$LAB/send" rehearsal 'bash /lab/scenario.sh up'
# Wait for PASS up and LAB_RC=0. Send each next command separately.
"$LAB/send" rehearsal 'bash /lab/scenario.sh check'
"$LAB/send" rehearsal 'bash /lab/scenario.sh population'
"$LAB/send" rehearsal 'bash /lab/scenario.sh stop && sync && systemctl poweroff'
wait
```

For fresh testing use `bash "$LAB/launch.sh" fresh clean`. For mixed testing
use `python3 "$LAB/pair.py" clean`. Choose unused lowercase disk names.
After a failed offline assertion, keep dispatch disabled. Record the node
state, inspect history separately and reconcile the offline inventory
before any deliberate test dispatch. Never equate service activation with
completion of recovery. The runner checks the PBS API as well.

The retained `updated` checkpoint includes the version 26.12.01 write.
Launch a separate child of it to test `down` or `start`. To verify an
independent logical backup, launch another child and send only
`bash /lab/db.sh logical` while PBS is stopped. This restores a custom
archive into a new labrestore database and compares SHA-256 of the entire
ordered pbs.job COPY stream. Run this once per disposable child. The
helper refuses to overwrite an existing restore. Keep the archive and
guest disks private. Power off the guest after the verification.

## Measuring large-history cold starts

Select 250,001 completed synthetic jobs by placing the single line
`250001` in `media/history.count` before creating the lab ISO. Omitting
the file preserves the 220,001-job rehearsal. Use a clean checkout for
`media.sh` so it copies the PTL libraries from the same commit. Check
that the seed contains 365 distinct history timestamps. The SQL helper
checks the complete sorted ID list against a known digest. The digest is
a fixture check only. Use SHA-256 for artifact and snapshot integrity.

1. Complete the upgrade guest preparation through `db.sh seed` in the
   table above. Power off, hash and preserve the disk. Create independent
   overlays for the vendor RPMs, the pinned integration build and the
   instrumented candidate. Keep the QEMU model, CPU count, RAM, logging,
   /etc/hosts, DNS settings and PostgreSQL version identical.
2. Start the vendor branch once. On each candidate branch use `up`
   instead. This excludes RPM work and temporary habitat starts from the
   measurements. On each branch stop PBS, disable automatic startup,
   run `bash /lab/db.sh inspect`, power off, hash and protect this parent.
3. Launch at least three independent children per parent. In every
   guest run the following commands in order. Check each return code.
   Use separate physical CPUs for concurrent guests and record contention.
   A fresh guest has a cold page cache. The host cache can remain warm.

```sh
python3 -B /lab/recovery.py
python3 -B /lab/ptl_history.py
bash /lab/scenario.sh population
bash /lab/verify.sh baseline
bash /lab/scenario.sh stop
```

Report the median and range of each BENCHMARK metric with the installed
NEVRA. The monotonic clock starts before the asynchronous service request.
Process visibility is polled at 250 ms. The first successful job-owner
`qstat -Bf` includes authentication, retry delay (2 s) and a bounded
command timeout (5 s). The guest administrator checks the MoM version because it is hidden
from ordinary owners. MoM readiness is the first subsequent observation
of a new registration log and a matching usable or administratively
offline node, checked once per second. Report a lost offline bit as a
separate release failure. Keep dispatch disabled. Guest boot, population
checks, PTL assertions and shutdown are outside the timings.

In the single-node history fixture, use `bash /lab/offline.sh check`
after recording the original state. Exit 3 means the expected administrative
restriction was lost and the node is free. Preserve that failure. For this
specific fixture, the approved offline inventory contains just pbs-lab.
After reviewing the mismatch, run `bash /lab/offline.sh reapply`, repeat
`bash /lab/offline.sh check` and then run the PTL and population checks.
Stop on any other error. Both modes require a queued job and disabled
dispatch. Neither mode enables scheduling. Never use this fixture as an
inventory for any other cluster.

The instrumented server reports microseconds for the synchronous job
search. Database time is wall time outside callbacks, including fetch,
row conversion and cleanup. Reconstruction and enqueue are subsets of
callback time. Resolver time covers calls through get_addr_of_nodebyname
during that search and may overlap other phases. Do not sum overlapping
metrics. Clock failure invalidates the timing. Uninstrumented RPMs have
no internal timings. Report those as unavailable. Run
`python3 -B packaging/tests/vm/test_recovery.py` outside the VM to exercise
the log checks for both fixture sizes and invalid summaries.

## PTL and controller restore with a live execution host

Use a new pair from the clean parent. All operations below are confined to
the two guests. The controller and MoM must have different disks. Run
`bash /lab/mixed.sh controller old` on the controller and
`bash /lab/mixed.sh old` on the peer. Wait for the node to become free.
Run the following on the controller, checking status after every command.

```sh
bash /lab/live-jobs.sh seed
python3 -B /lab/ptl_restart.py record 23.06.06
systemctl restart pbs
python3 -B /lab/ptl_restart.py verify 23.06.06
bash /lab/restore-controller.sh upgrade
python3 -B /lab/ptl_restart.py verify 23.06.06
systemctl restart pbs
python3 -B /lab/ptl_restart.py verify 23.06.06
echo hostname | runuser -u labjob -- bash -c 'cd "$HOME"; exec /opt/pbs/bin/qsub -q lab -h -N onlynew' >/root/candidate.id
qstat -f "$(cat /root/candidate.id)" | grep 'Job_Name = onlynew'
bash /lab/restore-controller.sh restore
python3 -B /lab/ptl_restart.py verify 23.06.06
if qstat -xf "$(cat /root/candidate.id)" >/tmp/candidate 2>&1; then exit 1; fi
grep -i 'Unknown Job Id' /tmp/candidate
bash /lab/live-jobs.sh finish
```

Confirm the same MoM and job process on the peer throughout the sequence.
PTL checks stable job identity, queue and execution fields across restarts
and compares native client text and JSON as the owner. The running job
must retain its session and attempt count. The short finished job can
lack a session ID. The controlled restore stops PBS, checks datastore
compatibility, reinstalls the vendor RPMs, sets the candidate trees
aside, then restores and compares the original configuration, install
tree, spool and PostgreSQL data together. Keep the backup local and
private. Discarding post-checkpoint writes is safe only in this dedicated
rehearsal. Never restore a live production cluster with these scripts.

For an all-candidate restart, start a second pair with
`mixed.sh controller new`, install and upgrade the peer with `mixed.sh old`
and `mixed.sh new`, then run seed, record, restart, verify and finish with
the installed MoM version. Run `mixed.sh submit`, `client.sh old` and
`client.sh new` on that peer only after the running-job test completes.
