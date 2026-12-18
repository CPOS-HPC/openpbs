# Release history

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
