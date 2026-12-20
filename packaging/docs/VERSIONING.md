# Version policy

The downstream version uses YY.MM.PP. Change PP for a new software revision and reset RELEASE
to 1. A packaging-only revision increments RELEASE. Both profiles share the same revision number.

1. Set VERSION and RELEASE in packaging/VERSION. For example use
   VERSION=26.12.09 and RELEASE=1 for the next software change.
2. Synchronize AC_INIT in configure.ac and pbs_version in the root and
   downstream SPEC. Keep @PBS_VERSION@ in openpbs.spec.in. Update the
   pbs_release default in all three SPEC files to N.hardened%{?dist}.
   Use RELEASE=2 on make for a temporary packaging build.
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
suffix. The default is 26.12.08-1.hardened.el8. Both profiles supersede
26.12.07-1.hardened.el8. RPM orders 1.compat.el8 below 1.hardened.el8
for each software version. Keep the profiles in separate repositories.
Preserve upstream Vendor attribution and keep the role names unchanged.

## Publishing a release

Push one new `YY.MM.PP-N` tag without a `v` prefix. Use the commit containing
the intended version, spec files and workflow. For example, after preparing
the next revision, run these commands from a clean checkout of that commit.

```bash
tag="$(sed -n 's/^VERSION=//p' packaging/VERSION)-$(sed -n 's/^RELEASE=//p' packaging/VERSION)"
python3 -B packaging/scripts/release.py check-tag "$tag" &&
  git tag -a "$tag" -m "OpenPBS $tag" &&
  git push origin "refs/tags/$tag"
```

The [RPM workflow](../../.github/workflows/rocky8-rpm.yml) checks the tag
against `packaging/VERSION`. It builds and tests both profiles on Rocky
8.10, 9 and 10. All six jobs must succeed. The read-only preparation job
validates the original bundles against the tested RPMs and the commit,
profile, source and verification records. On a retry it uses the latest
attempt for each target within the same workflow run. Branch pushes, pull
requests and manual runs also check the bundles but cannot publish.

For a new tag, a separate read-only job in the
[`rpm-signing` environment](RPM-SIGNING.md) signs and verifies all 60 RPMs
and rebuilds the bundles. Other events rehearse the same process using
a disposable key. The public rehearsal inputs expire after one day.

The [post-signing VM gate](../tests/vm/release/) requires all six targets
to pass on clean Rocky guests and a separate report job to validate 24
sets of evidence. VM jobs consume the same immutable artifact ID used
for publication. Failed or missing evidence blocks draft creation.

Only the publication job receives write permission. It checks the remote
tag and consumes the signed artifact by ID. Its draft contains six ZIPs,
24 role RPMs, `INSTALL.md`, `RPM-GPG-KEY-openpbs.asc`, `SHA256SUMS` and
`SHA256SUMS.asc`, plus `VM-REPORT.md`. It checks all 35 asset digests and the tag again
before publishing. Each ZIP includes its SRPM, debug packages, provenance
and checksums. The [templates](../release/) generate installation and
verification instructions and release notes.

Re-run failed jobs for transient failures. If a draft already exists,
inspect it first. The workflow refuses to overwrite drafts or published
releases. Remove only a confirmed incomplete draft before retrying.
Use a new version and tag for changes to committed files. A manual
dispatch on a tag is a rehearsal.
