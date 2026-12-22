# OpenPBS 26.12.08

This independent RPM build uses the full
[OpenPBS master snapshot](https://github.com/openpbs/openpbs/commit/cd7ab5edaf03dcac2f1cb9e2f42d75eb117d468a)
of 2026-04-10. Upstream attribution and licensing remain in the source tree.
The previous packaging baseline lives on packaging/23.06. The maintenance line
is packaging/26.12 and integration results also go to develop.

| Build | Server RPM | Build command |
|---|---|---|
| Hardened (default) | `openpbs-server-26.12.08-1.hardened.el8.x86_64.rpm` | `make -C packaging all` |
| Vendor-compatible | `openpbs-server-26.12.08-1.compat.el8.x86_64.rpm` | `make -C packaging all PROFILE=compat` |

The table shows the EL8 filenames. The same commands on a prepared
[native Rocky 9 or 10 builder](docs/NATIVE-EL9-EL10.md) produce
`.el9` or `.el10` packages using that release's system libraries.

Run `rpm -q openpbs-server` to identify the installed build. The RPM
Release field carries the label for every role. Both profiles use the same
package names. Publish them in separate repositories to avoid switching
profiles during upgrades. Use `make -C packaging bundle` or
`make -C packaging bundle PROFILE=compat` to verify and zip an existing build.

On a prepared, clean Rocky 8.10 checkout run

```sh
make -C packaging version check-version check
make -C packaging all JOBS=8
make -C packaging rebuild JOBS=8
```

The source archive contains the committed downstream tree except packaging/.
The SRPM includes the rendered SPEC and any extra packaging patches.
Local builds and the six CI build artifacts are unsigned. Use the
[signed release process](docs/RPM-SIGNING.md) for new tags and verify
downloads using the instructions attached to that release.

* [Official RPM comparison and optional compatible build](docs/OFFICIAL-BUILD.md)
* [26.12.08-1 signed EL8 RPMs: upgrade from 23.06.06, mixed versions, recovery and rollback](docs/VM-RESULTS-26.12.08-1.md)
* [Opt-in cgroups v2 for CPU and NVIDIA jobs](docs/CGROUPS-V2.md) · [Rocky 8, 9 and 10 VM results](tests/vm/v2/README.md)
* [26.12.03 live-job and rollback results](docs/VM-RESULTS-26.12.03-1.md) · [Cgroups and GPU tests](tests/gpu/README.md)
* [250,001-job recovery benchmark](docs/RECOVERY-250001.md)
* [26.12.01 Rocky VM results](docs/VM-RESULTS-26.12.01-4.md) · [VM runner](tests/vm/README.md)
* [Build and test](docs/BUILD.md) · [Version policy](docs/VERSIONING.md)
* [Attempt-aware accounting replay](examples/accounting/README.md)
* [Upstream synchronization](docs/UPSTREAM-SYNC.md) · [85-commit review](docs/UPSTREAM-DELTA-26.12.01.md)
* [Compatibility](docs/COMPATIBILITY.md) · [Upgrade rehearsal](docs/UPGRADE-23.06.06-TO-26.12.01.md) · [Rollback](docs/ROLLBACK.md)
* [Release checklist](docs/RELEASE-CHECKLIST.md) · [Packaging](docs/PACKAGING.md)
* [Patch queue](docs/PATCH-MANAGEMENT.md) · [Troubleshooting](docs/TROUBLESHOOTING.md)
