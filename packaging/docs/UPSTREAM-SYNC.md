# Integrating upstream

Verify that origin identifies the downstream fork and upstream identifies
the official OpenPBS repository before fetching or publishing.
Record a clean downstream commit, archive prior RPMs and verify their hashes.
Inspect existing branch tips and divergence before creating a new branch.

```sh
git status -sb
git remote -v
git branch -avv
git remote get-url upstream
git fetch upstream --prune
git fetch upstream --tags
next=$(git rev-parse upstream/master)
old=$(cat packaging/UPSTREAM)
git merge-base --is-ancestor "$old" "$next"
git log --oneline "$old..$next"
git diff --stat "$old" "$next"
git switch -c integration/upstream-next develop
git merge --no-ff "$next"
```

Stop on a failed command. Resolve divergent histories and tag collisions
with the maintainers. If next is already an ancestor, skip the merge.
For a conflict inspect the base and each parent, preserve upstream fixes,
then reapply the narrow downstream changes by hand. Compare all three SPEC versions
and transfer upstream edits to the downstream template. Review each staged
resolution, complete the merge and record the decisions.

Update UPSTREAM with the full SHA, update VERSION and the delta ledger,
remove redundant patches, then run the build, rebuild and lab tests. Check
git merge-base --is-ancestor "$next" HEAD and git diff "$next" HEAD.
Fast-forward local develop and the maintenance branch only after review.
Use a separate integration if they have diverged. Publishing requires
independent authorization.

The 26.12 integration started at 7b6aa443045238a8e3128e70bb67266b79cc5014.
Merge c8786cd691e5a06d65f9aa4d4d70fffd87a28939 has that first parent and
cd7ab5edaf03dcac2f1cb9e2f42d75eb117d468a as second parent. No conflicts
occurred. The merge tree differed from upstream only in .gitignore and
the original packaging directory. Later commits added version defaults and the Python fallback.

## Reviewing individual stability and security fixes

For each proposed fix record the upstream issue or advisory, full commit
ID, affected release range, prerequisite commits and a reviewer. For an
embargoed issue keep details in the private security process until public
disclosure. Confirm applicability against the exact downstream source
and inventory local changes in the affected call path. Check for an
equivalent patch already present before applying anything.

Reproduce the failure on an isolated synthetic fixture. On a dedicated
branch from the intended base use `git cherry-pick -x <reviewed-sha>` for
a directly applicable commit. For a manual backport retain the original
author and SHA and describe each adaptation. Review the resulting diff
for changes to protocol, schema, privileges, hooks, restart behavior and
client-visible output. Keep any unrelated refactoring separate.

Require a regression that fails before and passes after the change.
Rebuild both profiles from clean sources, verify SRPM rebuilds and
checksums, repeat the affected PTL and mixed-version matrix, and rehearse
cold restoration including running jobs. Link evidence and residual risks
in the PR. Update the delta ledger, changelog and version according to the
version policy. Record the rollback SHA and preserve the last verified
artifacts. Retire the backport when the upstream fix is integrated.
