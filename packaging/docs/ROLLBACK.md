# Rollback decision

**Keep scheduling and client access disabled throughout restoration.**
The [26.12.08-1 rehearsal](VM-RESULTS-26.12.08-1.md#rollback) reproduced
loss of the administrative offline flag on both downgrades to the official
23.06.06-0 RPMs and on all five starts from the original vendor checkpoint.
The job history remained intact in both downgrade tests.

The [release 4 tests](VM-RESULTS-26.12.01-4.md) used the supplied
23.06.06-0 binaries. A clean cold restore and RPM downgrades from both
hardened and compat lost the administrative offline flag. The stopped
databases had nd_state=1 before upgrade and nd_state=1025 after upgrade.
All three boots of the old version reported free before dispatch.
The [release 2](VM-RESULTS-26.12.01-2.md) and
[release 1](VM-RESULTS-26.12.01.md) tests had observed the same behavior
with rebuilt 23.06.06 packages.

Compare the approved offline inventory against pbsnodes before dispatch.
Reapply missing restrictions, verify each node and obtain operator review
before resuming work. A successful RPM transaction and intact job history
alone do not qualify automatic rollback.

Before upgrade, archive the original role-specific RPMs and their dependencies.
Take a consistent cold copy of PBS_HOME including datastore, credentials,
server_priv, sched_priv, mom_priv, hooks, spool and accounting, plus pbs.conf,
external configuration, module links and unit overrides. Preserve owners,
permissions, ACLs, xattrs and labels. Export a verified logical database
backup as an independent recovery path. Protect secrets and test restoration.

If services fail, recovered jobs differ, accounting diverges or authorization
changes unexpectedly, isolate clients and dispatch. Preserve the failed state
and any post-cutover writes. Obtain an explicit reconciliation decision for
new jobs before restoring an older snapshot. Stop the full lab stack, test
the original matching RPM transaction with rpm -Uvh --oldpackage --test,
then install the matching set. Restore the coordinated pre-upgrade state,
including PostgreSQL files only with a compatible stopped PostgreSQL engine.
For logical restore use a clean matching instance and verified dump.
Never mix stale MoM job files with an unrelated database snapshot.

Start in isolation. Confirm version marker, schema, queues, nodes, job IDs,
history, reservations, hooks, accounting and daemon reconnection before
reopening access. A changed version marker can run habitat on downgrade too.
Treat failure to restore or unexplained post-cutover writes as a stop condition.
