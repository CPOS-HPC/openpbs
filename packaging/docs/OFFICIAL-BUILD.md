# Rocky Linux 8.8 RPM build comparison

The default is 26.12.05-1.hardened.el8. The optional
26.12.05-1.compat.el8 targets the observable compiler and linker settings
of the supplied OpenPBS 23.06.06-0 x86_64 binaries. The tables below
record the original release 2 and release 3 comparison.

**Keep the package sets in separate repositories.** Both profiles have
the same RPM names. At equal release numbers hardened sorts above compat.
A higher numeric release wins regardless of profile. Only enable the
intended repository. The compat executables use non-PIE and lazy binding.

## Build and verify

Use the [Rocky 8.10 builder](BUILD.md) with elfutils installed. From a
clean checkout run the following commands.

```sh
make -C packaging all PROFILE=compat
make -C packaging rebuild PROFILE=compat
make -C packaging verify PROFILE=compat
/usr/libexec/platform-python packaging/tests/vendor-profile.py
```

The profile requires the full debug package set. PROFILE=official remains
an alias for PROFILE=compat.
It writes to artifacts/compat, including RPMS/x86_64, SRPMS, logs,
checksums and manifests. Use PROFILE=compat for clean, compare and
smoke as well. The default clean preserves this directory. The generated
SRPM embeds the flags and probe choices. Its rebuild needs no additional
flag macros. The RPM target alone is an intermediate step. Use all or
verify for the binary checks.

The reference ZIP was openpbs_23.06.06.rockylinux_8.8.zip, SHA-256
`a4800110f7369ff35f17b401026e119a097e407637e32c2f29a85ffbc80d58cc`.
All nine RPM digests passed. The archive supplied neither an SRPM nor
a build log. The digests identify the supplied bytes and do not establish
publisher authenticity. Only metadata and hashes are tracked in
[rocky88.json](../rpm/rocky88.json). To repeat the reference check,
set OFFICIAL to the absolute directory containing all nine extracted
RPMs and run the following commands from the checkout root.

```sh
LC_ALL=C.UTF-8 /usr/libexec/platform-python packaging/scripts/vendor.py \
  "$OFFICIAL" 23.06.06-0 artifacts/compat/manifests/reference.json
make -C packaging compare PROFILE=compat OFFICIAL="$OFFICIAL"
```

## Evidence from 18 December 2026

| Property | Supplied 23.06.06-0 | Default 26.12.01-2 | Compatible 26.12.01-3 |
|---|---|---|---|
| Rocky / GCC | 8.8 / 8.5.0-18 | 8.10 / 8.5.0-31 | 8.10 / 8.5.0-31 |
| RPM / payload | 4.14.3 / xz 2 | same | same |
| C and C++ compilation | generic x86-64, -g -O2, C++11 | EL8 distribution hardening | matches reference DWARF flags |
| 51 common executables | EXEC, partial RELRO | PIE, full RELRO | EXEC, partial RELRO |
| Six common shared objects | PIC, lazy binding | PIC, immediate binding | PIC, lazy binding |
| MoM direct hardware libraries | hwloc | hwloc, numa, udev, pciaccess | hwloc |
| Server / execution / client ELF files | 57 / 50 / 43 | 58 / 51 / 44 | 58 / 51 / 44 |
| Scriptlets after version normalization | reference | same | same |

All nine RPM headers record the same OPTFLAGS across these builds.
The downstream SPEC invokes %set_build_flags. The v23.06.06 tag SPEC
does not. The actual compiler records and ELF properties differed on
all 57 common paths in release 2, even though their RPATHs matched.
Release 2 failed the compatibility check as expected.

For release 3 the [SPEC fragment](../rpm/official-flags.inc) replaces
%set_build_flags. It sets CFLAGS and CXXFLAGS to `-g -O2`, clears
CPPFLAGS and LDFLAGS, and suppresses three optional configure probes to
reproduce the direct MoM library list. The original build environment
may simply have lacked those development packages. The release 3
generated Makefile confirmed these values and `hwloc_lib = -lhwloc`.

The configure invocation in both downstream logs matches the default
v23.06.06 tag SPEC after substituting PBS_VERSION.

```sh
../configure PBS_VERSION=26.12.01 --prefix=/opt/pbs \
  --with-pbs-server-home=/var/spool/pbs --with-database-user=postgres
```

There is no explicit PTL, PMIx, ALPS or SWIG switch. SWIG can still
be auto-detected. The scriptlets confirm the install prefix, server
home and database user. The exact vendor command line, environment,
preprocessor definitions and unrecorded linker options cannot be
reconstructed from this ZIP. No bitwise equivalence is claimed.

## Verification scope

The [validator](../scripts/vendor.py) reads each runtime role separately
and resolves DWARF producer strings using the matching debuginfo and
shared DWZ data. It ignores the Red Hat GCC package revision while
retaining the compiler version, date, language and recorded switches.
It checks the role inventory, ELF type, RELRO, binding, RPATH/RUNPATH,
direct dependencies, RPM header fields and normalized scriptlets.
The 57 common paths matched the reference in release 3 with the
following upstream JSON additions.

* Each runtime role adds libpbsjson.so.0.0.0. Its producer and binding
  settings match libpbs. Its library list is checked separately.
* qstat and pbsnodes additionally link libcjson.so.1 and libpbsjson.so.0.
* The RPMs require cjson and the server and execution roles add chkconfig.
  The full RPM comparison also records file and exported symbol changes.

These are build checks. The [release 2 VM results](VM-RESULTS-26.12.01-2.md)
used a local rebuild of 23.06.06. They do not qualify the supplied
vendor binaries or release 3 for deployment. No recovery patch was used.

The [release 4 VM rehearsal](VM-RESULTS-26.12.01-4.md) tested the supplied
23.06.06 RPMs with both labelled builds, including physical rollback.

## Rebuild result

The direct build and independent SRPM rebuild both passed verification.
Their vendor.json reports had identical SHA-256
`7987e0a7d645ccef531af07a875020df1690efcee827330596d8ecd9e42e908a`.
This digest covers the extracted build evidence. Package timestamps and
build IDs are outside this comparison. The tested release 3 SRPM SHA-256
was `4d1fcd1d7cdea001b8517c0b9001d5ccf2b31090312336fd24b1f1c75d63b63a`.
