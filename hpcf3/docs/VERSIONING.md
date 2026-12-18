# Version policy

HPCF3 uses YY.MM.PP. Change PP for a new software revision and reset RELEASE
to 1. A packaging-only revision increments RELEASE. The prospective local
tag name is v26.12.01-hpcf3.1. It has not been created.

1. Set VERSION, RELEASE and VENDOR in hpcf3/VERSION. For example use
   VERSION=26.12.02, RELEASE=1 and VENDOR=hpcf3 for the next software change.
2. Synchronize AC_INIT in configure.ac and pbs_version in the root and
   downstream SPEC. Keep @PBS_VERSION@ in openpbs.spec.in. Update the
   pbs_release default in all three SPEC files to N.hpcf3%{?dist}.
   Use RELEASE=2 on make for a temporary packaging build.
3. Run make -C hpcf3 check-version. Commit the reviewed files, changelog
   and any new baseline tests before building. Run all, rebuild and smoke.
   Preserve historic thresholds, fixtures and earlier release references.

AC_INIT supplies PACKAGE_VERSION. PBS_AC_PBS_VERSION in m4/pbs_version.m4
accepts an explicit PBS_VERSION and substitutes VERSION and PACKAGE_VERSION.
The SPEC passes the same value to configure. The build checks the generated
Makefile, header and SPEC. PRINT_VERSION_AND_EXIT reports this value. The
runtime version omits the RPM release. Verify the manifest and installed
commands together. Software version changes never imply schema, wire,
JSVERSION or libtool version changes.

RPM bindings enforce the historical ordering
23.06.06-0 < 23.06.06-0.hpcf3.1.el8 < 26.12.01-1.hpcf3.el8
< 26.12.01-2.hpcf3.el8 < 26.12.02-1.hpcf3.el8. No Epoch is used.
