# 26.12.02-1 development evidence

## Provenance

The [clean Rocky 8 run](https://github.com/CPOS-HPC/openpbs/actions/runs/50300973699)
at develop commit `54ac57c1f3d74f68e2ce97d76d59e5bb6493e6b2` qualifies
the 26.12.01-4 **build pipeline**. Both profiles built RPMs and SRPMs,
rebuilt from source, verified the manifests and passed the offline server,
execution and client installations, database matrix and queuejob hook.
The following SHA-256 values identify the GitHub artifact archives.
Retention is 30 days. Preserve a verified copy before any release.

| Profile | GitHub artifact | Archive SHA-256 |
|---|---|---|
| hardened | [17229297902](https://github.com/CPOS-HPC/openpbs/actions/runs/50300973699/artifacts/17229297902) | `2a72d02892194a9f8ca5013309f7189a72abdc87b55797eefaa38285bc843375` |
| compat | [17228939076](https://github.com/CPOS-HPC/openpbs/actions/runs/50300973699/artifacts/17228939076) | `be00d44fd05e06464cb0a04acf930d0e4b73b5660ad574beaf0986dac25bfd53` |

The VM tests used the supplied Rocky 8.8 vendor RPMs and a separate local
26.12.02-1.hardened.el8 build from
`ee62a68f341942afeec382116f27f0b6c3de859e` on Rocky 8.10 x86_64 with GCC
8.5.0, PostgreSQL 10.23, PBS schema 1.5.0 and upstream
`cd7ab5edaf03dcac2f1cb9e2f42d75eb117d468a`. The development change adds
timing only. The package verifier passed. The following are SHA-256
values of the exact RPMs installed on the controller and execution peer.

| Role | 23.06.06-0 | 26.12.02-1.hardened.el8 |
|---|---|---|
| server | `2785dcdfaf9b22fde5b94e370792a0b15851d395e319cde000cee2179b0b09ab` | `a0f8ad64d0941a6bc53548d1b45cad42429ace82420cfbdc71e78a98ce5fc33d` |
| devel | `0b353904d1834b0e4737e65c962fa0ae21b09c98a45879e995c1d1269e534f1a` | `3a0766edfbf11f9c4b08af006190e4cc716903c17b81f299045efa6d5e1597b0` |
| execution | `7da43b13ac5fb595c0171f49badca941772956c41a6d5415567ec16a3b70a767` | `aba4a0f665ea3668d1a39999f313388a4a0c96d5fd44c96b35d55d7440fb03b0` |
| client | `002df8aa183a30ffe91a7d4ce9640671d06c7bce3c716c4d79e05a61e3fbec0c` | `3198eaa3ce134f3f17eca2df11ab9da176aa932c1fc843ccc6e0507e1286f78f` |

See the [large-history benchmark](RECOVERY-250001.md) for repeated cold starts.

## Live-job matrix

Two separate pairs of SELinux-enforcing Rocky 8.10 QEMU guests communicated
only through anonymous socket pairs. The [lab procedure](../tests/vm/README.md)
uses PTL in CLI mode and checks authenticated job-owner output. It compares
the full job ID, name, state and queue across PTL, text and JSON. It also
checks owner, queue time, start, assigned vnode, run count and the active
session across restarts, plus the three queued subjobs of a held array.

| Server / MoM | Observation |
|---|---|
| Vendor / vendor | Submit, finish, delete, hold array, queue, run and restart passed. |
| Development / vendor | Upgrade and another server restart retained the same live attempt. The remote MoM and workload PIDs were unchanged. |
| Restored vendor / vendor | Full controller restore preserved the original completed, queued, running and array jobs. The job created only after the checkpoint was absent. |
| Development / development | Fresh controller, upgraded peer, job submission and running-job restart passed. Both client RPM versions could query, submit and delete. |

The rollback used a SHA-256 checked cold archive of the entire PBS home
including PostgreSQL and spool, the installation tree and configuration.
The old RPM transaction was followed by restoring and comparing the archive
and a second datastore preflight. The original running job kept the same
session with run_count 1. After explicit deletion, dispatch resumed in the
test pair and the previously queued job finished with exit status 0.

The large-history guest is a separate experiment. Its vendor cold start
lost the administrative offline bit again. Keep scheduling disabled and
reconcile node restrictions as described in [rollback](ROLLBACK.md).
No automatic rollback, production deployment, signing or promotion is
qualified. The development compat build has no live-job VM result here.
