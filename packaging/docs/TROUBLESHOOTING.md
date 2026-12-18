# Troubleshooting

* **Ancestry or version failure** — Check packaging/UPSTREAM against the merge
  parents, verify a full clone and run make -C packaging check-version. Preserve
  any local changes and commit intended source before building.
* **Unknown PyConfig or PyStatus** — Upstream #2662 uses the 3.8+ API. Verify
  that the EL8 compatibility commit is in Source0 and the Python headers match
  the interpreter. Do not weaken compiler checks.
* **Dependencies** — Inspect rpm --eval '%dist', rpmspec -q --buildrequires
  and dnf module list postgresql in the disposable root. Expect .el8,
  PostgreSQL 10.23 and the system Python headers. The provider for
  postgresql-devel may be libpq-devel. Enable PowerTools inside the image
  for development headers. Recreate the image for stream conflicts. Do not
  bypass GPG checks or RPM dependency checks.
* **Podman storage or mapping errors** — Use a builder with local storage
  and subordinate ID ranges. A single mapping cannot represent postgres
  ownership. The local build fallback handles only libtool-ltdl-devel.
  If user namespaces are blocked, move to a provisioned builder.
* **Compile failure** — Look for the first error in logs/build.log and inspect
  BUILD/openpbs-26.12.01/build/config.log. Retry with JOBS=1 for ordering
  problems. Check free space, memory, compiler flags and Python selection.
  Upstream emits Automake warnings, duplicate file entries and libtool
  relinking messages. Review changes to these warnings. Never suppress
  unpackaged files, hardening or dependency checks.
* **Patch failure** — Rebase the failing change in a scratch clone with the
  earlier queue applied. Re-export it and check the generated SPEC. Never
  skip a failed patch. Verify with the release's own SRPM.
* **Verification failure** — Review logs/verify.log or logs/rebuild.log.
  Check that SOURCES, SPECS and manifests belong to the same build. For ELF
  failures examine readelf -d and rpm -q --whatprovides in the target root.
  Use ldd only on trusted payloads in disposable environments.
* **Smoke warnings** — Containers without systemd PID 1 may report a failed
  bus connection during daemon-reload. Inspect the enabled link, preset,
  scriptlet status, generated configuration and logs. A version check does
  not validate service startup, PostgreSQL ownership, security policy,
  database recovery or a production upgrade.

## Validation environment

The first build used offline Bubblewrap namespaces on Rocky 8.10 with a
private system toolchain snapshot and RPM database. The checkout had no
Mock and rootless Podman lacked subordinate IDs. Separate private copies
were used for server plus devel, execution and client. The PostgreSQL server
dependency needed fakeroot for its ownership operation in the single-ID
server copy. OpenPBS itself installed through ordinary RPM transactions.
The snapshots contain more packages than a minimal base image. Retest on a
clean image with multiple IDs and a systemd VM before a release. The Podman
and Docker recipes remain untested on this host.

The GitHub tag release had no attached reference RPMs. Installed client and
devel headers support partial comparisons only. Full upstream ABI comparison,
upgrade and rollback require trusted release-0 RPMs for all roles.
