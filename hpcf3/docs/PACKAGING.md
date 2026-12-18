# RPM policy and review

The downstream SPEC derives from the pinned openpbs.spec. Compare with
`diff -u openpbs.spec hpcf3/packaging/rpm/openpbs.spec`. Its only changes are
the release default, two insertion comments and %set_build_flags in %build.
The driver materializes the requested release and Patch entries into
artifacts/SPECS. Configure generates a separate upstream SPEC under BUILD.
The release is embedded in the SRPM. There is no Epoch. The internal version
remains 23.06.06. Keep VERSION and the pin fixed throughout this branch.

Use RELEASE=1, 2, 3 and so on. Record the exact value in the release build
invocation and CHANGELOG. For a permanent new default update pbs_release
in the downstream SPEC template. The driver reads that default. Never
reuse a published NEVRA. rpm.labelCompare verifies the transition from 0 to
0.hpcf3.1.el8 to 0.hpcf3.2.el8. Distribution flags enable stack protection,
PIE where applicable, RELRO, immediate binding, debug symbols and generic
x86_64 tuning. Prohibit native CPU tuning, Ofast and unreviewed LTO or ABI
changes. Automatic ELF symbol requirements may vary with hardening flags.

## Lifecycle hazards

* Server includes MoM, scheduler, communication and client commands.
  Execution includes MoM and commands. Client excludes daemons. Install one
  role per machine. Devel supplies headers and static archives.
* The three roles run ldconfig and normally pbs_postinstall on install and
  upgrade. It can read, save and replace /etc/pbs.conf, update links and
  module files, populate /var/spool/pbs, write db_user, set ownership,
  update scheduler files, enable pbs.service, reload systemd and install a
  preset. Server passes postgres. The configuration is generated outside
  the RPM file list. The profile scripts are config(noreplace).
* Server and execution ship pbs.service and restore /etc/init.d/pbs in
  posttrans. Their pbs_iff and pbs_rcp are root-owned mode 4755. Client
  only ships setuid pbs_iff. Preserve the upstream symlinks and permissions.
* On final removal pbs_preuninstall can stop PBS and related services,
  disable units and remove integration files. Postun runs ldconfig and
  leaves configuration and state for manual handling. Devel runs ldconfig.
  Review the actual rpm -qp --scripts output and the programs it invokes.
* Starting PBS later can invoke habitat and database maintenance. No live
  upgrade, schema migration, large-history recovery or service restart is
  covered here. Require an approved outage, tested database and configuration
  backups, and a separate rollback plan before any production work.

## Comparison and signing

Place trusted original openpbs-{server,execution,client,devel}-23.06.06-0.x86_64.rpm
files in a directory and run `make -C hpcf3 compare OFFICIAL=/absolute/path`.
Review manifests/*.diff for file lists, modes, owners, symlinks, flags,
Requires, Provides, Conflicts, Obsoletes, scripts, dynamic symbols, SONAME
and NEEDED entries. Differences are review evidence. The symbol comparison
cannot prove type-level ABI compatibility. Use abidiff with matching debug
data before accepting a library change. Never execute untrusted reference RPMs.

Unsigned artifacts are retained. rpm -K checks package digests here and
does not authenticate a publisher. After independent review, transfer copies
to the authorized signing environment. Use its managed rpmsign --addsign
workflow, verify signatures with the approved public key, regenerate hashes
for signed copies and publish only through a separately authorized release
process. Keep signing keys outside builders and source control.

For a partial comparison run `hpcf3/scripts/compare-installed.sh` from the repository root. It queries the host RPM database read-only for installed release-0 packages and writes manifests/installed-*.diff. It cannot recover original RPM payloads or validate their signatures.
