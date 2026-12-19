# Native Rocky Linux 9 and 10 RPMs

Use an isolated x86_64 builder for each major release. Keep one clean Git
checkout per target. The driver checks the local RPM macros, Rocky release,
glibc and architecture. Reusing a checkout across targets overwrites build
outputs. For the [CI container workflow](BUILD.md#pull-request-evidence),
select the native image with `make -C packaging builddeps ROCKY_VERSION=9`
or `ROCKY_VERSION=10`. The default remains Rocky 8.10. Use the same
`ROCKY_VERSION` when running the role installation tests.

| Tested release | glibc | GCC | Python | PostgreSQL | RPM |
| --- | --- | --- | --- | --- | --- |
| Rocky 9.9 | 2.34 | 11.5.0 | 3.9 | 13.23 | 4.16.1.3 |
| Rocky 10.3 | 2.39 | 14.4.1 | 3.12 | 16.16 | 4.19.1.1 |

## Provision the builder

Use signed BaseOS, AppStream, CRB and EPEL packages for the target release.
With the distribution repositories and EPEL configured, run the following
as the administrator inside the disposable builder, from the checkout root.

```sh
dnf install -y dnf-plugins-core
dnf --enablerepo=crb install -y git make rpm-build redhat-rpm-config \
    python3 python3-rpm python3-setuptools patch cpio binutils elfutils \
    findutils tar gzip which diffutils file flex bison hostname shadow-utils \
    libpciaccess-devel numactl-devel systemd-devel gettext
dnf --enablerepo=crb builddep -y packaging/rpm/openpbs.spec
```

The PostgreSQL client headers come from `libpq-devel`. The server build
requires `postgresql-contrib` for its database setup. Use the system
`/usr/bin/python3` and corresponding development package. The generated
Makefile is checked for this interpreter even when an unversioned alias
exists in the builder.

## Build, verify and package

As the build user, with no production storage or credentials mounted,
run these commands in each builder. Compilation and verification work
offline once dependencies are installed.

```sh
set -e
for profile in hardened compat; do
    make -C packaging check PROFILE="$profile"
    make -C packaging all bundle PROFILE="$profile"
    make -C packaging rebuild PROFILE="$profile"
done
```

The default profile uses the system build flags. The compat profile retains
the pinned configure options, `-g -O2` and direct hwloc linkage. The driver
checks ELF membership and binding policy against the Rocky 8.8 reference.
EL9 uses RPATH. EL10 builders have produced both RPATH and RUNPATH.
The verifier links a small program with the native GCC driver to determine
which tag to require for EL10. Every ELF must match the expected tag and
the exact reference directories. Each
release uses its own compiler, RPM format, Python and library ABI. Exact
vendor header and dependency comparison remains specific to EL8.

Find the hardened ZIP, SRPM, binary RPMs and checksums under `artifacts/`
and the corresponding compat outputs under `artifacts/compat/`. Keep the
profiles in separate repositories. Verify `checksums/SHA256SUMS` from
each output directory. The rebuild step writes a second set of binaries
under `rebuild/` for independent validation.

## Test on native guests

Use a separate, loopback-only VM overlay for each profile and hierarchy.
Install the matching server and devel RPMs directly on the guest root.
Skip the EL8 payload and chroot steps in the older
[unified hierarchy procedure](../tests/vm/v2/README.md). Verify the
release with `rpm -q openpbs-server openpbs-devel`, and check the live
MoM and server root in `/proc/<pid>/root`. Require enforcing SELinux,
an empty queue and both hooks disabled before selecting one hierarchy.

Use `cgroups.sh`, `memory.py` and `faults.py` on a guest with mounted
v1 controllers. On v2, run the controller probe and start the delegated
unit before PBS. Run the job, parity, resize, device and restart checks in
the unified procedure. Only use the synthetic device fixture in the test VM.

## Native 26.12.05-1 results

Both profiles passed on both hierarchies on Rocky 9.9 (5.14.0-741.22.1.el9_9)
and 10.3 (6.12.0-264.16.1.el10_3). Each of the eight runs used a fresh
server and devel install, 2 vCPUs, 4 GiB RAM, zero swap, SELinux enforcing
and loopback only. The v1 guests explicitly enabled the legacy hierarchy.
On Rocky 10 use QEMU 9.2 or a separately validated emulator. The initial
7.2 provisioning attempts failed RPM integrity checks and were discarded.

Each run verified default-disabled hooks, single-host concurrent jobs,
CPU affinity, memory limits (16/128/16 MiB requests under a 64 MiB limit
returned 0/137/0), device access, owner attach, suspend/resume, rerun,
live MoM restart with job preservation, cleanup and ordinary jobs after
disabling the hook. The v2 runs also passed server restart, single-NUMA
publication, orphan cleanup, simulated resize with live tasks and BPF
checks using two virtual serial devices. Physical GPUs, multi-host resize,
multi-NUMA placement and swap or hugepage pressure remain separate tests.

All four SRPM rebuilds passed package verification. The original and
rebuilt RPM digests differed. The ELF .text sections of pbs_server.bin,
pbs_mom and qsub matched within each target and profile.
