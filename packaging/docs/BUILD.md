# Building on Rocky Linux 8.10

Use x86_64, glibc 2.28, system GCC 8, platform Python 3.6, RPM 4.14 and
PostgreSQL 10.23. Keep repository GPG checks, TLS verification and system
security policy enabled. Use a disposable builder with no cluster credentials,
no PBS mounts and no routes to production. Allow package repository access
only during provisioning. Keep at least 5 GiB free. Use a simple checkout path
without spaces, shell metacharacters or RPM macros.

## Provisioning

Prefer a managed clean EL8 Mock root with PostgreSQL stream 10, BaseOS,
AppStream and PowerTools. Feed the generated SRPM to
`mock -r "$EL8_CONFIG" --rebuild "$SRPM"` with an approved local configuration.
Check the root's actual Rocky release and stream. Never reset the host stream.
Check cjson and cjson-devel availability on the selected EL8 mirrors as well as chkconfig. Use signed distribution packages.

For a disposable container run these commands from the checkout root. The
image build runs DNF builddep against the downstream SPEC and enables the
module inside the image only. The target creates a builder image and leaves
the host package database alone. Use a local filesystem with subordinate
UID/GID ranges for rootless Podman. Use a fresh clone to avoid relabeling the
working checkout or exposing unrelated files. Commit all intended changes before cloning.

```sh
make -C packaging builddeps ENGINE=podman
stage=$(mktemp -d)
git clone --no-hardlinks . "$stage/src"
podman run --rm --network=none --userns=keep-id -e HOME=/tmp \
  -v "$stage/src:/src:Z" -w /src localhost/openpbs-builder:8.10 \
  make -C packaging all rebuild JOBS=8
(cd "$stage/src/artifacts" && sha256sum -c checksums/SHA256SUMS)
```

For Docker use ENGINE=docker, replace podman with docker and use
`--user "$(id -u):$(id -g)"` in place of `--userns=keep-id`.
Keep the resulting artifacts in the staged clone. For a dedicated VM, apply
the builder image's DNF steps inside the VM, then build as an ordinary user.
A native builder must already have the correct stream and dependencies.
The local check validates the baseline. rpmbuild performs the full
BuildRequires check. The output root is always the checkout's artifacts directory.

On a provisioned Rocky 8.10 host missing only libtool-ltdl-devel, the driver
automatically runs rpmbuild in a single-ID Bubblewrap namespace with a private
copy of the EL8 RPM database and writable development directories. It needs
bwrap, user namespaces, a quiescent RPM database and the installed Rocky 8
signing key. The helper fetches the matching 2.4.6-25 RPM over HTTPS before
isolation. Set LTDL_RPM to an absolute local path for offline use. It checks
the signature and NEVRA and installs into the namespace, which has no host
PBS paths or network. Other missing packages require a provisioned builder.
This fallback shares the host toolchain and is unsuitable for clean-root certification.

## Targets and outputs

Run `make -C packaging TARGET`. The default target is all.

| Target | Effect |
|---|---|
| version / check-version | Print and check VERSION, AC_INIT, SPEC defaults and upstream ancestry |
| check | Validate ancestry, clean Git state, platform, macros, tools and PostgreSQL contrib |
| builddeps | Build the Podman or Docker builder image |
| source | Archive downstream HEAD, validate patches and materialize the SPEC |
| srpm | Prepare source and run rpmbuild -bs |
| rpm | Prepare source and run rpmbuild -ba |
| verify | Inspect packages and verify hashes without running the payload |
| all | Build both formats and verify |
| bundle | Verify and zip the selected RPMs and SRPM with a profile label and checksums |
| rebuild | Rebuild the selected SRPM in an empty artifacts/rebuild and verify |
| compare | Compare to local reference packages supplied via OFFICIAL |
| smoke | Build a test image and install into three offline containers |
| clean | Remove generated build outputs and preserve artifacts/vm |

Use `make -C packaging all RELEASE=5 JOBS=8` for the next revision and pass
the same RELEASE to rebuild. SLIM=1 suppresses debug subpackages for local
tests. Default concurrency is the smallest of CPU affinity, one job per
2 GiB available memory and 16, with a minimum of one. In memory-limited
containers set JOBS explicitly. SOURCE_DATE_EPOCH defaults to the downstream Git
commit time. A custom value also sets archive member times. Build times,
paths, toolchain updates and build IDs can still change package hashes.

Archive results before the next build. Source preparation replaces SOURCES
and SPECS. Both srpm and rpm replace prior binary and source RPM output.
Use a separate clone for each concurrent release. Check logs/build.log,
logs/verify.log, logs/rebuild.log, manifests/build-info.json, packages.txt,
dependencies.txt and checksums/SHA256SUMS under artifacts. Rebuilt RPMs and
their own manifests and checksums live under artifacts/rebuild.

For an independent rebuild transfer the SRPM and its trusted digest to a
fresh prepared builder. Verify its digest first, then run as an ordinary user

```sh
top=$(mktemp -d)
rpmbuild --define "_topdir $top" --define "_smp_mflags -j8" --rebuild "$SRPM"
find "$top/RPMS" -name '*.rpm'
```

## Installation tests

Run `make -C packaging smoke ENGINE=podman` or use Docker. Only the image build
needs public repository access. Runtime dependencies are provisioned before
any local RPM is supplied. The three disposable containers use --network=none
and receive only their role's RPMs via stdin. Each checks RPM transaction
resolution, installs with scriptlets, checks setuid mode, runs qstat and
qsub with --version and resolves dynamic ELF libraries with ldd. See
logs/smoke-{server,execution,client}.log. The server container also runs a queuejob fixture and a
private, socket-only PostgreSQL schema and restore test. No PBS daemon is started. Review scriptlet messages even after exit zero.

With trusted release-0 RPMs, repeat each role in its own offline VM snapshot.
Install the matching release-0 set, save configuration and file metadata,
use rpm -Uvh --test then rpm -Uvh on the downstream set, run installed.sh,
and review the configuration diff. In the same disposable VM test
rpm -Uvh --oldpackage --test and then rpm -Uvh --oldpackage with the original
set. Repeat the checks and discard the VM. Never use this as a database
rollback procedure or import production job history into package tests.

Run make -C packaging check source srpm rpm verify rebuild for all stages.
The separate srpm step is optional because rpm also produces an SRPM.
Use a full clone. The source audit compares each tar entry with its Git blob
and mode. The build must be clean, including new untracked files.
The old artifacts-23.06.06 directory is outside the clean target.
For service-level tests see [the VM procedure](UPGRADE-23.06.06-TO-26.12.01.md).

## Pull request evidence

The [Rocky Linux RPM gates workflow](../../.github/workflows/rocky8-rpm.yml)
runs on pushes and pull requests targeting `develop` or `packaging/**`,
on manual dispatch and on [version tag pushes](VERSIONING.md#publishing-a-release).
Each release runs both hardened and compat in separate
jobs. The EL8 check names and artifact prefixes stay unchanged.

| ROCKY_VERSION | Native RPM target | PostgreSQL | Artifact prefix |
|---|---|---|---|
| 8.10 | .el8 | 10.23 | rocky8 |
| 9 | .el9 | 13.x | rocky9 |
| 10 | .el10 | 16.x | rocky10 |

Use a fresh checkout on a disposable x86_64 Docker runner for each job.
For example, run `ROCKY_VERSION=10 PROFILE=compat bash packaging/tests/ci-rocky.sh`
from the repository root. The original `PROFILE=hardened bash packaging/tests/ci-rocky8.sh`
entry point still selects 8.10. Only image provisioning needs network access.

Each job checks the RPM target, runs offline policy, recovery and accounting
tests, builds and verifies the RPMs, rebuilds the SRPM in a fresh container
and checks the package and bundle digests. Separate containers install
server with devel, execution and client. Server tests run an isolated
PostgreSQL dump and restore, schema checks and a Python hook. The EL8
upgrade procedure still requires PostgreSQL 10.23.

Match the artifact's commit to downstream_commit in manifests/build-info.json.
A PR run tests GitHub's merge ref. Release assets come from the successful
tag run at the tagged SHA. Retain its artifact IDs and GitHub digests
with the release record before the 30-day expiry. Check both checksum lists
from their respective output directories and the bundle digest. The builder
RPM inventory and image IDs accompany the logs. Failure logs are uploaded
as well. A failed run cannot qualify a candidate. These gates do not start
PBS daemons. Live cgroup enforcement needs the [VM tests](NATIVE-EL9-EL10.md#test-on-native-guests).
[RPM signing](RPM-SIGNING.md) runs separately after verification. PTL,
rollback review and deployment approval remain separate.
