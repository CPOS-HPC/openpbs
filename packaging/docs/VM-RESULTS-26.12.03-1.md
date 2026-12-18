# 26.12.03-1 development evidence

Four independent pairs of Rocky Linux 8.10 guests passed the
[PTL rehearsal](../tests/vm/README.md#ptl-and-controller-restore-with-a-live-execution-host).
Each pair used a private anonymous socket pair, SELinux enforcing,
PostgreSQL 10.23, hstore, PBS schema 1.5.0 and synthetic jobs.

| Test | Hardened | Compat |
|---|---|---|
| Fresh server, upgraded execution peer, restart with a running job | Pass | Pass |
| Remote submission and successful completion, old and new standalone client submit/query/delete | Pass | Pass |
| Vendor server restart, server upgrade and restart with the vendor MoM | Pass | Pass |
| Vendor controller restore with a live MoM and original process | Pass | Pass |
| Post-restore explicit deletion and dispatch of the queued job, exit 0 | Pass | Pass |

For each profile, the fresh pair had two PTL observations and the upgrade
pair had five. Each pair retained one session and one attempt. The remote
MoM and workload PIDs were unchanged. The owner could still read completed,
queued, held array and running jobs via text and JSON. PTL checked the
three subjobs. The restore reinstalled the original packages and restored
and compared the archived PBS home including PostgreSQL and spool, install
tree and configuration. A held job submitted only after the backup was
absent after restore. Production writes would need separate reconciliation.

The hardened server also passed the [cgroups v1 lab tests](../tests/gpu/README.md)
with no accelerator attached. Hardware isolation remains untested.
The [250,001-job measurements](RECOVERY-250001.md) used earlier versions.
These four pairs tested live continuity with a small job set. They do not
provide new large-history timings or qualify automatic rollback.

## Exact inputs

The [vendor RPMs](VM-RESULTS-26.12.02-1.md#provenance) are the same supplied
23.06.06-0 Rocky 8.8 files. The local Rocky 8.10 x86_64 builds used GCC
8.5.0, RPM 4.14.3 and upstream `cd7ab5edaf03dcac2f1cb9e2f42d75eb117d468a`.
Hardened used `53d772049325f7ff56508b11ddc647bfc50c2947` and compat used
`9a975a4e7794dd7ac1534f8876f1a5ae9817996b`. The latter merged packaging
and CI files. The trees outside packaging were identical. Both package
verifiers passed. The table gives SHA-256 for the local VM input RPMs.

| Role | 26.12.03-1.hardened.el8 | 26.12.03-1.compat.el8 |
|---|---|---|
| server | `e4ed0659ae016dd1abb148bd8ad18982e0e0f3cb56f0a17f53aaa7dc05c3a37b` | `75f10f4c7b18b43d4729104dd7998a73a957203e70141d2815d3a88aef5e6cdf` |
| devel | `95ac716e6541cb0b6e0c9bac1ef1965ed0ddff9fc234af54df95be9815243952` | `7e04269a884d849d1756a83654deab92a276c469bb280fae13eb43d5d98f0259` |
| execution | `c1b234c0cd859a2244e463c02ac6690c9e5182ac22c457f43899628c78329436` | `5f8dfa2f1d3ac71dbedb1fed096bb0c3d4563b6623ba1869a8a65f5dd888e7f0` |
| client | `3c28febbd4479c2b5d727d68a65b243c51f6685c880773aa09162b33e6ef2478` | `0bc9e46e5211c7b21a42f2e37616f79191b1565be588ee25b93f9969ed658002` |

## Separate CI builds

[Rocky 8 run 50304734897](https://github.com/CPOS-HPC/openpbs/actions/runs/50304734897)
tested the GitHub merge revision `27fcaf2bbba6942d4bd13cdfbd3d184526abca26`.
Both builds, SRPM rebuilds, offline installs, datastore checks and hook
tests passed. The 30-day artifact archives have their own SHA-256 values.
Select and requalify the exact artifacts before release.

| Profile | GitHub artifact | Archive SHA-256 |
|---|---|---|
| hardened | [17231405592](https://github.com/CPOS-HPC/openpbs/actions/runs/50304734897/artifacts/17231405592) | `38a20537244fb99c60a1ecb0b819f44ee5f6bd489edce3f6bb1f3fd97d8ce005` |
| compat | [17229534773](https://github.com/CPOS-HPC/openpbs/actions/runs/50304734897/artifacts/17229534773) | `96bec4ec61b59508b815caa91bcb433c7bbcae58b4656475e33ca56a2e330135` |
