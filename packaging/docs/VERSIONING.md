# Version policy

The downstream version uses YY.MM.PP. Change PP for a new software revision and reset RELEASE
to 1. A packaging-only revision increments RELEASE. Both profiles share the same revision number.

1. Set VERSION and RELEASE in packaging/VERSION. For example use
   VERSION=26.12.02 and RELEASE=1 for the next software change.
2. Synchronize AC_INIT in configure.ac and pbs_version in the root and
   downstream SPEC. Keep @PBS_VERSION@ in openpbs.spec.in. Update the
   pbs_release default in all three SPEC files to N.hardened%{?dist}.
   Use RELEASE=5 on make for a temporary packaging build.
3. Run make -C packaging check-version. Commit the reviewed files, changelog
   and any new baseline tests before building. Run all, rebuild and smoke.
   Preserve historic thresholds, fixtures and earlier release references.

AC_INIT supplies PACKAGE_VERSION. PBS_AC_PBS_VERSION in m4/pbs_version.m4
accepts an explicit PBS_VERSION and substitutes VERSION and PACKAGE_VERSION.
The SPEC passes the same value to configure. The build checks the generated
Makefile, header and SPEC. PRINT_VERSION_AND_EXIT reports this value. The
runtime version omits the RPM release. Verify the manifest and installed
commands together. Software version changes never imply schema, wire,
JSVERSION or libtool version changes.

The build driver renders N.hardened or N.compat before the distribution
suffix. The default is 26.12.01-4.hardened.el8. Both profiles supersede
numeric releases 2 and 3. RPM orders 4.compat.el8 below 4.hardened.el8,
and both below 5.compat.el8. Keep the profiles in separate repositories.
Preserve upstream Vendor attribution and keep the role names unchanged.
