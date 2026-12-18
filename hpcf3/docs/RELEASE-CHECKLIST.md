# Release gates for 26.12.01-1.hpcf3.el8

## Passed in the local lab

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
  and a package-only upgrade and downgrade using the previous HPCF3 RPMs.
- [x] Run Rocky 8.10 systemd guests, fresh submission and deletion,
  running-job restart, scheduler reconnect, mixed MoM and standalone
  client tests. See the [lab results and limits](VM-RESULTS-26.12.01.md).
- [x] Compare all 220,001 synthetic IDs across the old and new builds.
  Verify the full job table after an independent logical restore and
  read a new held job after RPM downgrade.

## Remaining gates

- [ ] Clean multi-ID Mock or container build.
- [ ] Rehearse with the exact vendor RPMs and production-like topology.
  Resolve loss of the administrative offline flag after 23.06.06 restore and downgrade.
  Qualify recovery time on representative hardware with realistic histories.
- [ ] FreeIPA, SSSD, GSS requirements, site hooks, cgroups, GPUs and MPI.
- [ ] Open OnDemand, XDMoD replay and external library ABI sign-off.
- [ ] Approve recovery objectives, backup and restore rehearsal, signing,
  release tag, publication and deployment separately.

Evidence is in artifacts/vm, artifacts/logs, manifests and checksums. This is an unsigned
downstream candidate. Do not promote while gates remain open.
