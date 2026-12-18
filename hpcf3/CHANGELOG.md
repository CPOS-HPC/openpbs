# Release history

## 26.12.01-1.hpcf3.el8

* Merge all 85 upstream changes through cd7ab5ed without squashing.
* Establish independent downstream versioning and archive committed sources.
* Integrate cJSON and chkconfig dependencies and preserve EL8 Python 3.6
  embedding with an isolated legacy initialization path.
* Add Git archive, EVR, PostgreSQL, hook and disposable VM regression tests.
* See the compatibility report for JSON, authentication and ABI review gates.

## 23.06.06-0.hpcf3.1.el8

* Pin upstream v23.06.06 and retain its package split and lifecycle scripts.
* Use EL8 build flags, ordered SRPM patches, offline verification and isolated install tests.
* Ship no source changes. Recovery, database schema and protocol are unchanged.
