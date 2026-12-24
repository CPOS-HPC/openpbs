# Patch header

Include these fields in the commit message above the unified diff.

```text
Description: What changes
Motivation: Observed problem and impact
Upstream reference: Repository and full commit SHA, or local-only rationale
Compatibility: EL8, ABI, protocol, database and configuration effects
Risk: Failure modes and rollback
Regression tests: Reproduction and measurable pass criteria
Maintainer: Responsible team or person
```

See [queue maintenance](../docs/PATCH-MANAGEMENT.md). The initial series is empty.

The [downstream port manifest for issues 24–30](PORTS-24-30.md) records
source attribution, Git commits, evidence and rollback steps.
