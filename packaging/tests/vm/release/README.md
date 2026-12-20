# Signed Rocky release gate

The [workflow](../../../../.github/workflows/rocky8-rpm.yml) tests both
profiles on Rocky 8.10, 9 and 10. A new version tag uses the production
signer. Other events exercise the same gate with a disposable key. Only
the tag path can create a release. No job boots an unsigned candidate.

The host verifies the pinned Rocky GenericCloud image and stages a local
DNF repository with the matching container. QEMU boots two provisioning
disks per target with no NIC. The guest installs distribution dependencies
with GPG checks enabled and configures the boot hierarchy. Each test uses
a new overlay backed by one of the powered-off, read-only provisioned
disks. No host PBS services, host cgroups or GPU passthrough are needed.

| Fresh guest | Checks |
| --- | --- |
| v1 | Server and devel, legacy memory, CPU, cpuacct, cpuset, devices and error paths |
| v2 | Server and devel, delegation, limits, swap, NUMA, policy, synthetic resize and device fixtures |
| client | Client only, installed version and qstat |
| execution | Execution only, installed version and pbs_mom |

Every guest verifies the primary fingerprint, detached signature, ZIP,
inner checksums, ten RPM signatures and four standalone role hashes.
Server tests additionally exercise disabled defaults, baseline jobs,
live scheduling, memory pressure, attach, suspend, resume, rerun,
MoM restart, kernel cleanup and ordinary work after disabling the hook.
Device checks exercise real kernel enforcement on virtual serial devices.
Physical GPUs, multi-host upgrades and history recovery have separate labs.

Inspect the Actions summary and the report artifact for the six results.
Each VM artifact retains serial logs, kernel output and disk chains for
30 days. Re-run failed jobs for transient errors. The report uses the
latest attempt per target for the same signed artifact ID. If the signing
inputs expire, re-run all jobs. A new signing artifact needs six new results.
To update a cloud image, update the version and SHA-256 together in
`run.sh` and check all profiles in a PR before tagging.
