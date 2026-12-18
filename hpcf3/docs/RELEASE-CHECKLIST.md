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

## NOT RUN or outstanding

- [ ] Clean multi-ID Mock or container build and systemd VM qualification.
- [ ] Official RPM upgrade and rollback with active PBS data. Live submission,
  scheduler reconnect, MoM recovery, mixed peers and 220,000-job benchmark.
- [ ] FreeIPA, SSSD, GSS requirements, site hooks, cgroups, GPUs and MPI.
- [ ] Open OnDemand, XDMoD replay and external library ABI sign-off.
- [ ] Approve recovery objectives, backup and restore rehearsal, signing,
  release tag, publication and deployment separately.

Evidence is in artifacts/logs, manifests and checksums. This is an unsigned
downstream candidate. Do not promote while gates remain open.
