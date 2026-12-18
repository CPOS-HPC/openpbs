# Compatibility assessment for OpenPBS 26.12.01

**Decision: keep in the lab.** The reference is v23.06.06. Evidence covers
the merged snapshot and EL8 build, without any production data or services.
The actual site configuration, hooks, CA/KDC, portal, GPU inventory, MPI
stack and XDMoD parser were unavailable.

## Version and storage paths

* AC_INIT, PBS_AC_PBS_VERSION, the generated Linux pbs_version.h and command
  output agree. No PBS_MAJOR_VERSION or PBS_MINOR_VERSION migration switch
  was found. Buildutils and the root Makefile require no additional override.
  The CI PTL metadata helper substitutes its own fixture version. Upstream CI
  moved to Rocky 9 and cannot qualify Rocky 8. PTL wrappers parse dotted
  versions with version_tag and LooseVersion. Scheduler PTL reads its log.
  Recheck numeric ordering in any external scripts that parse leading zeros.
* src/cmds/scripts/pbs_postinstall.in can save or replace pbs.conf, create
  module files, update directories and enable systemd integration during an
  upgrade. Final uninstall can stop services. RPM transaction success cannot
  establish successful startup. pbs_init.d.in compares qstat --version with
  PBS_HOME/pbs_version. A mismatch in either direction calls pbs_habitat.
  It checks the embedded version, can rerun postinstall, runs database setup
  for a server, can process MoM job files and writes the version marker at
  the end. Do not spoof the marker. Inspect logs even when startup returns zero.
* src/lib/Libdb/pgsql/pbs_db_schema.sql and pbs_schema_upgrade are unchanged.
  Both target 1.5.0. A verified 1.5.0 database needs no new DDL. On an
  existing datastore pbs_habitat calls pbs_db_utility upgrade_db. It compares
  PG_VERSION with postgres -V, can examine pgsql.old or pgsql.forupgrade
  before normalizing PostgreSQL 10 vs 10.23, temporarily edits database
  access rules and calls the schema utility. Check saved runtime files,
  ownership, PG_VERSION, backup integrity and restored pg_hba.conf. The
  schema utility exits early for a current schema. The DES-to-AES threshold
  is 14.0 and neither release crosses it. A missing version file or older
  schema requires separate investigation. The actual cluster was not queried.
* #2664 preserves the write offset when a PostgreSQL attribute array grows.
  db_job.c now deletes keys using hstore minus text[]. A private PostgreSQL
  10.23 cluster accepted the packaged DDL, large hstore value and key removal.
  pg_dump and pg_restore preserved 65,536 bytes and schema version 1.5.0.
  This SQL test does not exercise the C encoder, pbs_dataservice, production
  startup, large-history recovery or cross-version writes.
* JSVERSION remains 2200. pbs_upgrade_job has separate legacy branches for
  800 and 1900. The changes in job.h are function declarations. No downstream
  edits to schema, DIS, TPP, batch or inter-server protocol numbers were made.
  PBS_BATCH_PROT_VER remains 2 and IS_PROTOCOL_VER remains 4. MoM sends its
  PBS_VERSION in mom_server.c. node_manager.c checks the protocol number and
  records the version as a node attribute. That is insufficient evidence
  of negotiated authentication or mixed-peer compatibility.

## Changes requiring application tests

| Area | Impact and release gate |
|---|---|
| Job recovery | #2621 requeues PRERUN with KEEP_STATE. #2609 restores only offline, MoM-offline, maintenance, sleep and provisioning flags directly. Reconcile transient node states after reconnect. #2706 fixes EXITED substate assignment during stage-out. Test exactly-once execution, checkpoint files and execjob_end. |
| Routing and deletion | #2647 validates resource names before routing. #2659 and #2552 change delete handling. Exercise malformed input through upstream functional tests, repeated IDs, array parents and history. |
| CLI and Open OnDemand | #2604 replaces the JSON generator with cJSON. #2676 rejects alternate output flags with -F JSON. #2678 combines repeated queue restrictions into comma-separated values. #2704/#2705 keep Job_Name, project and account identifiers as strings and distinguish Variable_List and resources. #2714 handles empty environment values. Replay portal commands and schema-sensitive consumers against numeric names, leading zeros, arrays, empty values and large limits. The invalid flag combination was rejected offline. The VM preserved a numeric-looking job name in JSON. Portal sessions remain untested. |
| Accounting and XDMoD | No direct accounting writer format change found. #2656 fixes multinode walltime after hook updates. #2652 adds resources_used.diag_messages from cgroups. Check E records, resource quoting and missing or zero values, then reconcile job counts, CPU/GPU usage and elapsed totals after an isolated ingestion replay. |
| Python and cgroups | #2631 improves systemd detection, #2629 parses process names in proc stat, #2635 preserves comments and #2650 changes stderr reporting. Export the active hook, events, order and configuration. Merge site overrides into the updated hook and explicitly reimport it in the lab. Installing an RPM does not establish which hook the server has distributed. Test CPU sets, memory enforcement, GPU device access, cleanup after failures, MPI and MoM restart. A synthetic queuejob hook passed with isolated Python 3.6. Other hook APIs and custom hooks need testing. |
| Authentication and ACL | #2624 hardens setuid pbs_rcp. #2622/#2642 change server and queue host ACLs, including subnet handling. #2681 adds service-user and interactive controls. PBS_AUTH_SERVICE_USERS defaults to root. #2691 extends interactive authentication and encryption, including GSS. Check PBS_PRIVILEGED_AUTH_USER, PBS_INTERACTIVE_AUTH_METHOD, PBS_INTERACTIVE_ENCRYPT_METHOD, principal mapping, forward/reverse DNS, manager/operator delegation and denied users with an isolated FreeIPA/SSSD realm. The default RPM includes munge but no libauth_gss. Sites requiring PBS GSS must qualify a GSS-enabled build first. FreeIPA logins alone do not establish that requirement. |
| Communication | #2683 restricts cookie propagation and removes legacy RM TCP use. Revalidate nested submissions, older polling tools, TPP router reconnect and mixed-version qsub -I, X forwarding and file staging. #2712 makes node partition visible to users. Review site disclosure policy. |
| Library consumers | libpbs.so.0 keeps version-info 0:0:0. Compared with the preserved downstream baseline, nm -D shows removal of add_json_node, free_json_node, free_json_node_list, generate_json and strdup_escape. The new libpbsjson library does not guarantee binary compatibility. Check linked consumers and rebuild dependent extensions. A full type-level ABI review remains open. |

## Live interoperability matrix

| Server | Peer | Result |
|---|---|---|
| 26.12.01 | 23.06.06 MoM | PASS, remote job exited 0 |
| 26.12.01 | 23.06.06 client | PASS, query, held submission and deletion |
| 26.12.01 | 26.12.01 MoM | PASS, remote job exited 0 |
| 26.12.01 | 26.12.01 client | PASS, query, held submission and deletion |

Both [release 4 profiles](VM-RESULTS-26.12.01-4.md) passed this matrix
using the supplied 23.06.06 RPMs with flatuid=True on the controllers.
The [release 2 rerun](VM-RESULTS-26.12.01-2.md) used a rebuilt 23.06.06
baseline and flatuid=True. See the [release 1 report](VM-RESULTS-26.12.01.md)
for the earlier role switch warning.

Use a coordinated upgrade unless these combinations pass a site-specific
rehearsal. No rolling-upgrade guarantee follows from stable protocol IDs.
