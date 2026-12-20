# Release history

## 26.12.08-1

* Require 24 isolated Rocky Linux VM installations after signing the six
  RPM bundles. Test both cgroup hierarchies and standalone role packages.
* Publish the VM regression report with each release and include its
  SHA-256 digest in the release notes.

## 26.12.07-1

* Sign and verify binary and source RPMs after all six Rocky Linux builds
  pass. Include the same signed role RPMs in the ZIPs and standalone downloads.
* Publish the GPG public key, signed SHA-256 checksums and bilingual
  verification instructions with each release.

## 26.12.06-1

* Automate GitHub Releases for version tags after both RPM profiles pass
  the Rocky Linux 8.10, 9 and 10 build and installation checks.
* Publish the verified ZIPs and role RPMs with SHA-256 checksums and
  bilingual installation instructions.

## 26.12.05-1

* Add optional whole NVIDIA GPU grants to the disabled v2 site hook.
* Verify the kernel device filter before admitting a job process.
* Keep the original cgroups v1 hook and CPU-only defaults.

## 26.12.04-1 (development)

* Ship a disabled, separate cgroup v2 site hook for CPU-only natural vnodes.
* Preserve the original v1 hook, configuration and default behavior.

## 26.12.03-1 (development)

* Remove the cgroups debug message that printed the entire job environment.
* Preserve device selection, visibility and configured limits.

## 26.12.02-1 (development)

* Measure startup job recovery phases and aggregate resolver calls.
* Preserve recovery behavior, history retention and the datastore schema.

## 26.12.01-4.hardened.el8 and 26.12.01-4.compat.el8

* Label the RPM Release, SRPM and ZIP with the build profile.
* Keep the default hardened and accept PROFILE=official as a compat alias.

## 26.12.01-3.el8 (optional compatibility build)

* Match the supplied Rocky 8.8 RPM compiler and linkage evidence.
* Verify the result against pinned DWARF, ELF and scriptlet metadata.
* Keep release 2 as the default hardened build in a separate output tree.

## 26.12.01-2.el8

* Use a numeric RPM release with the distribution suffix.
* Move build scripts, tests and documentation under packaging/.
* Keep the same OpenPBS runtime version and behavior.

## 26.12.01, original release 1

* Merge all 85 upstream changes through cd7ab5ed without squashing.
* Establish independent downstream versioning and archive committed sources.
* Integrate cJSON and chkconfig dependencies and preserve EL8 Python 3.6
  embedding with an isolated legacy initialization path.
* Add Git archive, EVR, PostgreSQL, hook and disposable VM regression tests.
* See the compatibility report for JSON, authentication and ABI review gates.

## 23.06.06, original downstream build

* Pin upstream v23.06.06 and retain its package split and lifecycle scripts.
* Use EL8 build flags, ordered SRPM patches, offline verification and isolated install tests.
* Ship no source changes. Recovery, database schema and protocol are unchanged.
