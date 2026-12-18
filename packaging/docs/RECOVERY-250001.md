# Cold recovery with 250,001 synthetic history jobs

All nine isolated starts passed authenticated client, PTL, MoM registration,
population and sampled history checks. **The vendor preparation start lost
the administrative offline state. All three children then reported free.**
Keep scheduling disabled until an operator reconciles node restrictions.
Neither downstream build lost that bit. No recovery optimization was applied.

## Readiness

Times are seconds from a monotonic clock in each guest. Each cell gives the
median followed by the minimum and maximum of three trials. See the
[per-run values](recovery-250001.json) and [reproduction procedure](../tests/vm/README.md).

| Server RPM | Process visible | Authenticated qstat | MoM verified |
|---|---:|---:|---:|
| 23.06.06-0 | 2.688 (2.286–2.904) | 430.908 (427.403–468.225) | 437.923 (433.238–473.940) |
| 26.12.01-4.hardened.el8 | 2.150 (2.137–2.664) | 443.181 (442.335–445.862) | 448.968 (448.412–452.160) |
| 26.12.02-1.hardened.el8 | 2.559 (2.227–2.860) | 460.064 (448.907–466.932) | 467.390 (454.913–472.614) |

The instrumented build's median client response was 16.883 s (3.8%)
later than the pinned integration build. Three concurrent TCG trials per
version cannot isolate instrumentation overhead from host load or cache
effects. Treat the figures as a screening baseline. They do not predict
production downtime. A running process was visible minutes before a
successful client request. MoM time is the first verified observation
after that request and includes polling and the cost of reading the log.

## Inside the instrumented job search

| Phase | Median seconds | Range |
|---|---:|---:|
| Entire synchronous search | 447.220 | 435.542–453.501 |
| Outside callbacks, including fetch and row conversion | 78.985 | 78.697–79.012 |
| All callbacks | 368.523 | 356.529–374.515 |
| Job reconstruction | 126.731 | 120.397–133.622 |
| Enqueue | 69.496 | 66.775–70.792 |
| MoM address resolution | 115.445 | 114.963–115.708 |

Each run processed 250,007 rows and reported 250,002 calls to the
instrumented resolver path. Decode, initialization and resolver failures
were all zero. Resolution accounted for 25.5–26.5% of the synchronous
search. Database time is a residual, not a PostgreSQL execution plan.
Callback subphases can overlap. Medians need not add to the median total.
The vendor and pinned builds have no corresponding internal counters.

**Proposed target for a future separately reviewed experiment:** reduce
median authenticated readiness by at least 15% relative to the instrumented
baseline (at most 391.054 s) and keep median MoM readiness at or below
467.390 s on a matched rerun. Retain every correctness gate, including
the one-year history, array state, running session and retry count.
Repeat paired trials with controlled host load before attributing a
speedup. Repeated successful host resolution is material in this fixture.
Any future cache experiment must be scoped to the search, preserve host
selection, retry transient failures and expire on leaving recovery. The
single-host synthetic data cannot establish behavior with DNS failures or
multiple MoMs. No cache, parallel recovery or database change is present.

## Method and evidence limits

- Each guest had four emulated Nehalem vCPUs and 12 GiB RAM, Rocky 8.10,
  SELinux enforcing, PostgreSQL 10.23, hstore and PBS schema 1.5.0. QEMU
  TCG guests used loopback only and identical static host resolution,
  stock logging settings and disabled dispatch. Guest caches started cold.
  The host cache was shared. Guests used separate CPU sets for the nine
  scored trials. Other lab work, including earlier probes, shared the host.
- The common stopped vendor seed held 250,001 synthetic completed IDs
  spread across 365 days plus six lab rows. The preflight, count and
  ordered ID digest passed. Each branch had one preparation start or
  upgrade, then a stop and an independent SQL inventory before creating
  three fresh child disks. Temporary habitat starts were excluded.
  SQL showed nd_state = 1 in the seed, 1024 in the prepared vendor parent
  and 1025 in both downstream parents. The three vendor trials share a
  parent that already lacked the offline bit. They are independent timing
  measurements but do not establish three independent losses of that bit.
- All scored runs used the corrected observer. The job owner ran
  `qstat -Bf`. The operator checked the current MoM version, state and
  a new node-up event. Early probes that attempted to read the privileged
  version field as an ordinary user were discarded for all comparisons.
- PTL checked the 364-day-old job, held job, queued job, held array and
  three queued subjobs. Owner text and JSON agreed for the tested fields.
  Each qselect scan found exactly 250,001 distinct in-range finished IDs.
  Additional checks covered the first and last job, dependency, exit codes
  and unchanged configuration. Running-job continuity and full controller
  rollback were tested independently in the [two-guest matrix](VM-RESULTS-26.12.02-1.md).
- The [pinned build](VM-RESULTS-26.12.01-4.md) used commit
  `b0df8ae6717af1b3df2029f3f858b62f6fee8c45` and server RPM SHA-256
  `5d21050ef3aaba07a0085bc133201c573a31264d07e8ae312032655e7cfce4b1`.
  Vendor and instrumented RPM hashes are in the two-guest matrix.
  Only aggregate synthetic observations are published.

| Local read-only checkpoint | SHA-256 |
|---|---|
| Common vendor seed | `930e237476cb2df10200cd1060478a164b8197090f8cee582847be3114fb7e5f` |
| Prepared vendor | `a9bc3b2d8239445b77aa21133574f6e818373511bed4812122cc4a3f4aa5b0d9` |
| Prepared integration | `2760f46890be1a9670c34947361ec00486e659a98302fa16dadf2b75bfca368c` |
| Prepared instrumented | `b0482ce58c278971c23eee345489d667fb50268633ccd8c998cb8e9a85878a1c` |
