# OpenPBS for HPCF3

Maintain the 23.06 line on `hpcf3/23.06`. The authoritative source is tag
`v23.06.06` at `be361a18ef37652bece0811ec709f0fe4fc52710`.
Only reviewed changes listed in [series](packaging/patches/series) enter the source build.
The working tree and downstream tooling stay outside Source0.

From the repository root on a prepared Rocky Linux 8.10 x86_64 builder run

```sh
make -C hpcf3 check
make -C hpcf3 all JOBS=8
make -C hpcf3 rebuild JOBS=8
make -C hpcf3 smoke
```

The last command needs a functioning Podman or Docker engine. The build never
installs OpenPBS on the host. Do not install these unsigned packages on a live
cluster. Read the [scriptlet review](docs/PACKAGING.md) first.

* [Environment, commands and isolated tests](docs/BUILD.md)
* [Package policy, comparison and signing](docs/PACKAGING.md)
* [Patches and backports](docs/PATCH-MANAGEMENT.md)
* [Troubleshooting and test limits](docs/TROUBLESHOOTING.md)
* [Release history](CHANGELOG.md)
