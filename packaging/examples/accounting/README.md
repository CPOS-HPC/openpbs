# Replay OpenPBS attempts from accounting records

Run these commands at the repository root with Python 3.6 or later.
The replay reads standard input and writes JSON. The regression also
uses the unmodified PTL accounting parser from this checkout.

```sh
python3 -B packaging/examples/accounting/attempts.py < packaging/examples/accounting/synthetic.txt
PYTHONPATH=test/fw python3 -B packaging/examples/accounting/test_attempts.py
```

## What the synthetic replay shows

Both readers receive identical Q/S/R/E lines. PTL's
[PBSAccountingLog](../../../test/fw/ptl/utils/pbs_logutils.py) retains
the last execution host per job and computes the E record's start minus
qtime. For job 101 this leaves only beta and a 3,600 s wait. The
reference importer preserves both attempts.

| Full ID | Initial wait (s) | Attempt | Vnode | CPUs | Retry wait (s) | Runtime (s) |
|---|---:|---:|---|---:|---:|---:|
| 101.example | 0 | 1 | alpha | 2 | — | 20 |
| 101.example | | 2 | beta | 4 | 3,580 | 30 |
| 102[3].example | 5 | 1 | alpha | 1 | — | 20 |
| 103.example | 2 | 1 | gamma | 8 | — | unknown |
| 103.example | | 2 | beta | 1 | unknown | 10 |

The [XDMoD 11 node utilization definition](https://open.xdmod.org/11.0/howto-node-utilization.html)
assumes exclusive nodes. Apply that formula to this synthetic example
with one vnode per physical node. During the first 30 s on alpha, summing
job durations gives 40 / 30 or 133.3%. The union of [0,20) and [10,30)
covers 30 / 30 or 100%. The allocation is 2 × 20 + 1 × 20 = 60 CPU-seconds.
These are a formula comparison and a local parser replay. There was no
XDMoD installation or warehouse import. Neither measure reports CPU
utilization. For physical node occupancy map vnodes to hosts before
merging intervals.

Across the trace beta has 40 occupied seconds and 130 allocated CPU-seconds.
The offline gap contributes zero. Gamma's unknown end excludes that attempt
from totals. The output reports the exclusion, so totals are only a lower
bound when evidence is missing.

## Reader contract and limits

- Use ordered, non-overlapping accounting files for one server and one
  job ID generation. Preserve full IDs including array indices and server
  suffixes. Partition reused IDs before replay. The timestamps in the
  fixture header are UTC. Durations use the integer fields in the payload.
- [acct.h](../../../src/include/acct.h) and
  [accounting.c](../../../src/server/accounting.c) define the record types
  and payloads. Preserve the first available ctime and qtime separately.
  Q records do not reset the initial wait. Each S opens a new attempt.
  R closes an attempt for rerun and E closes the final one. Match terminal
  records by job and start. A later S never supplies a missing end.
  A reported run_count above one on the first observed attempt makes the
  initial wait unknown. Missing counts stay null.
- Use the S allocation first and fall back to the matching terminal record.
  The reader supports static PBS vnode chunks with optional ncpus. Repeated
  chunks on a vnode add CPUs once per interval. Missing ncpus leaves CPU
  time unknown. Missing allocations and unknown durations are excluded.
  Dynamic node release, suspension and allocation changes require richer
  event data. Do not bill from this example.
- The example accepts shell-style quoting and assumes complete start
  records. It rejects ambiguous same-second starts, unmatched ends,
  inconsistent counters on a pair, and backward times. Other record
  types are ignored. Run only against synthetic or approved local exports.

The fixture needs no new server event or changes to job timestamps.
