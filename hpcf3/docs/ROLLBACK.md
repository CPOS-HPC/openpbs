# Rollback decision

Only a package-only round trip from HPCF3 23.06.06-0.hpcf3.1.el8 was
demonstrated. The marker in pbs.conf and a synthetic server_priv file
survived. No PBS daemon or datastore was active during that transaction.
A separate PostgreSQL dump and restore test passed. Neither proves a safe
live downgrade to official 23.06.06-0.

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
