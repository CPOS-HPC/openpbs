# Offline upgrade rehearsal

This is a disposable VM procedure. Production remains gated by the
[checklist](RELEASE-CHECKLIST.md). Use no production credentials or routes.

See the [executed VM rehearsal](VM-RESULTS-26.12.01-4.md) and [repeatable lab](../tests/vm/README.md) for the large-history and separate-peer tests.

## Alternative single-VM procedure for vendor RPMs

Provision PostgreSQL 10.23 server and contrib, Python 3.6, all runtime
dependencies listed by rpm -qpR, cpio, iproute, procps-ng, tar, systemd,
shadow-utils and util-linux. Verify the RPM signatures or trusted checksums.
Copy the checkout, artifacts and original 23.06.06-0 server, devel, client
and execution RPMs into the VM. Put originals in /srv/official. The fresh
test needs only the new set. Remove virtual NICs before testing. Leave only
loopback and use a fresh VM with no PBS installation or shared host mounts.

Inside each disposable VM set the hostname to pbs-lab, add 192.0.2.40/32 to
lo, and map 192.0.2.40 to pbs-lab.lab.invalid and pbs-lab in /etc/hosts.
Confirm local forward and reverse resolution. As root create the empty marker
/run/openpbs-disposable-vm. Run exactly one scenario in each snapshot.

```sh
packaging/tests/vm-integration.sh fresh
packaging/tests/vm-integration.sh upgrade
packaging/tests/vm-integration.sh mixed
```

Fresh checks queues, history, submission, deletion, completion, held and
queued jobs, arrays, dependencies, offline state and server restart with
a running job. Upgrade starts with official RPMs, saves cold state, changes
packages, checks recovered jobs and accounting, downgrades and restores.
Mixed runs extracted old client and MoM programs with private configuration
and libraries against the new server. Verify process paths and reported
versions. Extend this single-host test to separate disconnected lab machines
for actual cross-host authentication, production-like hooks and MPI.
Capture stdout, stderr and daemon logs. Discard each VM after inspection.
This older single-VM procedure remains unexecuted with vendor binaries.

## Before considering a change window

1. Record exact installed RPMs, scheduler and queue definitions, node states,
   reservations, hook exports, resources, ACLs, authentication and retention.
   Save service overrides and integration versions. Confirm the database
   user, PG_VERSION and pbs.info.pbs_schema_version in an approved environment.
2. Rehearse with synthetic 365-day history and at least 220,000 jobs. Record
   startup time, memory, recovered IDs and state counts, scheduler and MoM
   reconnect, dependency integrity and accounting totals. Exercise failures
   during PRERUN, stage-out and array deletion. Agree on limits before testing.
3. Verify a quiescent, restorable backup and original packages. Block new
   submissions and dispatch for the approved outage. Account for running
   jobs before any stop. Never combine PostgreSQL major upgrades with this test.
4. Test each transaction before applying it. Use one runtime role per node.
   Inspect configuration, module links, systemd presets, setuid modes, hooks
   and datastore logs before enabling work. Compare qstat -B, pbsnodes -a,
   qstat -xf, portal JSON and accounting against the saved baseline.
5. Keep external access closed until all gates pass. On divergence preserve
   evidence and follow [rollback](ROLLBACK.md).
