# Release gates for OpenPBS 26.12

## 26.12.03-1 development gates

- [x] Verify both [development profiles](VM-RESULTS-26.12.03-1.md) with PTL, mixed versions, new and old clients, live jobs and a full controller restore.
- [x] Verify memory enforcement, zero GPU inventory and hook failure on an isolated hardened VM.
- [ ] Complete the [physical NVIDIA checks](../tests/gpu/README.md) on approved hardware.
- [ ] Rehearse the selected release artifacts and review node restrictions before dispatch. Do not promote these local builds.

## 26.12.02-1 development gates

- [x] Verify the [hardened development matrix](VM-RESULTS-26.12.02-1.md) with stock and upgraded MoMs, a live job and complete controller restore.
- [x] Verify [nine cold starts with 250,001 synthetic IDs](RECOVERY-250001.md).
- [ ] Reconcile vendor offline state and verify exact release RPMs before promotion.
- [ ] Repeat live-job qualification on the compat artifacts selected for release.

## Release 4 validation

- [x] Check the supplied Rocky 8.8 vendor RPM hashes and the two build
  manifests. Start from a clean Rocky 8.10 disk and create a common cold
  baseline using the original server plus devel RPMs.
- [x] Exercise fresh installs, running-job restart, old and new MoMs and
  standalone clients on both builds. Upgrade both from the same database
  with 220,001 synthetic IDs. Compare the full job table after logical
  restore in separate guests. See the [profile comparison](VM-RESULTS-26.12.01-4.md).
- [x] Verify four independent cold starts per profile and check that the
  official old server can read the new held job after both downgrades.
- [ ] Preserve administrative offline state on rollback. The original
  vendor cold restore and downgrades from both profiles failed this check.
  Keep scheduling off and reconcile every node before dispatch.

## Release 2 validation

- [x] Build nine binary RPMs and one SRPM from commit 7d87af7a. Verify
  the source archive, package metadata, checksums and SRPM rebuild.
- [x] Upgrade the original 26.12.01 release 1 to release 2 on three
  offline Rocky 8.10 guests covering server plus devel, execution and
  client. All RPM transactions passed and pbs.conf was byte-identical
  immediately after each upgrade.
- [x] Enable the local MoM on the upgraded server guest. Start PBS,
  complete a job with exit 0, delete a held job and stop the service.
  Local transcripts are in artifacts/logs/release-2.
- [x] Run a fresh installation, restart with a running job and test both
  MoM and client versions against the release 2 server in isolated VMs.
- [x] Upgrade from rebuilt 23.06.06-0, restart release 2 with 220,001
  synthetic history IDs and compare all 220,008 job rows after logical
  restore. See the [release 2 report](VM-RESULTS-26.12.01-2.md).
- [ ] Preserve the offline node inventory during rollback. Both the
  original cold restore and RPM downgrade to 23.06.06 reported free
  before dispatch despite a stored administrative offline bit.

## Prior release 1 evidence

- [x] Preserve 23.06 branch and artifacts. Verify both parent SHAs, upstream
  ancestry and all 85 entries in the delta ledger.
- [x] Validate version defaults, generated headers and Makefiles, Git archive
  blobs and modes, ordered EVRs, nine binary RPMs, SRPM and clean rebuild.
- [x] Check SHA256, RPM digests, dependencies, file flags, service placement,
  scriptlets, setuid files, ELF build IDs and runtime library resolution.
- [x] Install server plus devel, execution and client in separate network
  namespaces. Resolve 58, 51 and 44 ELF payloads respectively. Test qstat,
  qsub, qmgr, qdel, pbsnodes and server daemon version outputs.
- [x] Exercise a queuejob hook, PostgreSQL 10.23 isolated DDL and dump/restore,
  and a package-only upgrade and downgrade using the previous downstream RPMs.
- [x] Run Rocky 8.10 systemd guests, fresh submission and deletion,
  running-job restart, scheduler reconnect, mixed MoM and standalone
  client tests. See the [lab results and limits](VM-RESULTS-26.12.01.md).
- [x] Compare all 220,001 synthetic IDs across the old and new builds.
  Verify the full job table after an independent logical restore and
  read a new held job after RPM downgrade.

## Remaining gates

- [x] Clean Rocky 8 container builds of both 26.12.01-4 profiles. See the [CI and controller evidence](VM-RESULTS-26.12.02-1.md).
- [ ] Repeat the vendor RPM rehearsal with production-like topology.
  Qualify recovery time on representative hardware with realistic histories.
- [ ] FreeIPA, SSSD, GSS requirements, site hooks, cgroups, GPUs and MPI.
- [ ] Open OnDemand, XDMoD replay and external library ABI sign-off.
- [ ] Approve recovery objectives, backup and restore rehearsal, signing,
  release tag, publication and deployment separately.

Evidence is in artifacts/vm, artifacts/logs, manifests and checksums. This is an unsigned
downstream candidate. Do not promote while gates remain open.
