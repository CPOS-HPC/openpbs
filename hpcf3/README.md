# OpenPBS HPCF3 26.12.01

HPCF3 maintains this independent downstream release. Its base is the full
[OpenPBS master snapshot](https://github.com/openpbs/openpbs/commit/cd7ab5edaf03dcac2f1cb9e2f42d75eb117d468a)
of 2026-04-10. Upstream attribution and licensing remain in the source tree.
The previous packaging baseline lives on hpcf3/23.06. The maintenance line
is hpcf3/26.12 and integration results also go to develop.

On a prepared, clean Rocky 8.10 checkout run

```sh
make -C hpcf3 version check-version check
make -C hpcf3 all JOBS=8
make -C hpcf3 rebuild JOBS=8
```

The source archive contains the committed downstream tree except hpcf3/.
The SRPM includes the rendered SPEC and any extra packaging patches.
Keep unsigned packages out of production pending the release gates.

* [Rocky VM results](docs/VM-RESULTS-26.12.01.md) · [VM runner](tests/vm/README.md)
* [Build and test](docs/BUILD.md) · [Version policy](docs/VERSIONING.md)
* [Upstream synchronization](docs/UPSTREAM-SYNC.md) · [85-commit review](docs/UPSTREAM-DELTA-26.12.01.md)
* [Compatibility](docs/COMPATIBILITY.md) · [Upgrade rehearsal](docs/UPGRADE-23.06.06-TO-26.12.01.md) · [Rollback](docs/ROLLBACK.md)
* [Release checklist](docs/RELEASE-CHECKLIST.md) · [Packaging](docs/PACKAGING.md)
* [Patch queue](docs/PATCH-MANAGEMENT.md) · [Troubleshooting](docs/TROUBLESHOOTING.md)
