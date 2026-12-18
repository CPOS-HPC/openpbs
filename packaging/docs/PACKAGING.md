# RPM policy and review

Three-way review used v23.06.06, upstream cd7ab5ed and downstream 7b6aa443.
Upstream added EL8 cjson-devel, cjson on the runtime roles, chkconfig for
server and execution, and SUSE dependency guards. The role split, file lists
and lifecycle scriptlets did not change in that diff. Both versions already
guard external pbs_version and pbs_release overrides. Keep the merged defaults
in openpbs.spec and openpbs.spec.in in sync with VERSION. Compare the current
root SPEC to packaging/rpm/openpbs.spec. Only two queue markers and
%set_build_flags differ. Configure generates a separate SPEC under BUILD.
The materialized SPEC in SPECS embeds the requested release for SRPM rebuilds.
See [version policy](VERSIONING.md). Distribution flags enable stack protection,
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
files in a directory and run `make -C packaging compare OFFICIAL=/absolute/path`.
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

For a partial comparison run `packaging/scripts/compare-installed.sh` from the repository root. It queries the host RPM database read-only for installed release-0 packages and writes manifests/installed-*.diff. It cannot recover original RPM payloads or validate their signatures.
