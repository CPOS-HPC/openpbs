# Integrating upstream

Preserve origin. At this integration both remotes resolved to the official
URL, so verify the intended fork separately before any future publication.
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
