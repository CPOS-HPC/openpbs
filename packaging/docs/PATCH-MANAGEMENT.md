# Maintaining the patch queue

Commit source changes directly on the downstream branch. They enter Source0
via git archive HEAD. Reserve the RPM queue for additional packaging-only
changes. Never list a change already present in Git. The EL8 Python fix lives
in Git and the initial queue is empty. Store plain unified Git diffs with
a/ and b/ paths under
packaging/patches. List one basename per line in series. Blank lines and lines
starting with # are ignored. The written order is authoritative. Prefix local
work with 0001-local- and upstream backports with 0001-backport-. Use a
unique four-digit sequence and a .patch extension.

1. Create a separate development branch or disposable clone from the downstream
   source commit. Apply existing patches in order before developing a dependent change.
   For a backport, inspect the upstream commit and its prerequisites, then
   use git cherry-pick -x in that development clone. Do not merge master.
2. Keep one change per commit. Use git format-patch -1 --stdout COMMIT to
   export the change. Include the fields in the patch README in the message.
   Review the entire diff, including generated files, permissions and licensing.
   Avoid binary diffs, mode-only changes and rename-only patches because
   EL8 RPM applies textual patches with patch -p1.
3. Copy the patch into packaging/patches and append its basename to series.
   Commit the patch and queue metadata, then run make -C packaging source. The driver checks and applies each patch to a
   temporary tree so later checks include earlier changes. It rejects duplicate
   content, unsafe names, symlinks and failed applications. Review the resulting
   PatchN and %patchN -p1 -F0 lines in artifacts/SPECS/openpbs.spec.
4. Commit CHANGELOG.md and choose a new release. Run the following from the
   repository root and inspect the logs, metadata and packaged patches.

```sh
make -C packaging all RELEASE=4
rpm -qlp artifacts/SRPMS/*.src.rpm
make -C packaging rebuild RELEASE=4
make -C packaging smoke
```

5. For recovery work, start with 0001-local-recovery-profiling.patch.
   Measure an unmodified baseline and the patched build with synthetic
   220,000+ job histories and a 365-day retention policy in a separate lab.
   Compare recovered counts, state, accounting and restart time. Gate cache,
   log aggregation and progress reporting on separate regression results.
   Include DNS failures, changed hostnames, stale entries and restart failures.
   Never use the production database or network for these tests.

When refreshing the base, re-evaluate each patch against upstream. Remove
merged fixes from series and the directory together. Record the upstream
resolution and rerun installation, upgrade and rollback tests.
