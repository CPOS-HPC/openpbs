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
