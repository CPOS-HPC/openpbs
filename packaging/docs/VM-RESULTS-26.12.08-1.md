# OpenPBS 26.12.08-1 on Rocky Linux 8.10

Both signed EL8 profiles passed upgrades from official 23.06.06-0, mixed
versions and four cold recoveries each with 220,001 synthetic history jobs.
**Both failed automatic rollback.** After downgrade, a node marked offline
by the administrator returned as free. Keep dispatch disabled until an
operator reconciles node restrictions.

## Rollback

| Starting disk | Stored nd_state | Server after boot | Node before intervention |
|---|---:|---|---|
| Original vendor checkpoint | 1 | 23.06.06 | free on 5/5 starts |
| Upgraded hardened | 1025 | 26.12.08 | offline on 4/4 cold starts |
| Upgraded compat | 1025 | 26.12.08 | offline on 4/4 cold starts |
| Hardened after RPM downgrade | 1025 before downgrade | 23.06.06 | free |
| Compat after RPM downgrade | 1025 before downgrade | 23.06.06 | free |

The low bit was set in all three stopped source databases. The original
vendor checkpoint reproduced the failure without an upgrade. Each time,
scheduling was still disabled and job 5 remained queued. The lab recorded
the failure, reapplied the known offline restriction and verified it.
After an explicit node reset and scheduling enable, job 5 completed with
exit status 0 on both downgraded guests. This recovery step leaves all
seven original failures in the [results](vm-26.12.08-1/summary.json).

Both `rpm -U --oldpackage` transactions preserved the held job submitted
after upgrade. Restoring an earlier controller backup in a separate
two-guest test removed the job submitted after that backup, as expected.
Freeze submissions and reconcile writes before reverting to a checkpoint.
Both directions of version change logged a failed copy of
`/usr/bin/pg_resetxlog`. Keep independent backups and follow the
[rollback procedure](ROLLBACK.md).

## Functional checks

| Test | Hardened | Compat |
|---|---|---|
| Fresh install, completed and deleted jobs, live job through quick restart | Pass | Pass |
| Upgrade, configuration, accounting, held, queued, array and dependent jobs | Pass | Pass |
| New server with vendor MoM and vendor server with new MoM | Pass | Pass |
| Vendor and new standalone clients against both servers | Pass | Pass |
| Controller upgrade, restart and backup restore with a live vendor MoM | Pass | Pass |
| Logical restore into a separate PostgreSQL database | Pass | Pass |

The [four isolated pairs](../tests/vm/README.md#ptl-and-controller-restore-with-a-live-execution-host)
used small live workloads. Remote jobs completed on the execution peer
with exit status 0 and matching accounting records. Both client versions
submitted, queried and deleted jobs. PTL, text and JSON checks agreed.
The running job kept its session and one execution attempt across five
observations per controller upgrade and restore. The MoM and job shell
kept their PIDs and process start times.

For the large-history tests, both profiles started from the same stopped
vendor disk. The [fixture](../tests/vm/history.sql) copied a successful
job into 220,001 finished rows spanning 365 history timestamps. Initial
recovery loaded 220,007 jobs. A new held job brought the upgraded disks
to 220,008. Each cold run enumerated every synthetic ID without duplicates
or omissions. All eight downstream runs reported zero decode, initialization
and resolver failures.

Eight independent guests audited the seed, original restore, both upgrades,
the first cold run per profile and both downgrades. PostgreSQL text COPY
of all synthetic rows produced SHA-256
`57347aa763837d48965fd9ec1f638bf6ed9666670fc07d83bc5442892273fd9f`
in every case. The read-only query on the isolated fixture was

```sql
COPY (SELECT * FROM pbs.job
      WHERE ji_jobid ~ '^1[0-9]{6}[.]pbs-lab$'
      ORDER BY ji_jobid COLLATE "C") TO STDOUT;
```

Separately, [pg_dump and pg_restore](../tests/vm/db.sh) preserved each
profile's complete 220,008-row job table, node state and schema. Each
restored table matched its own source hash. These checks ran without
starting PBS on the logical restore target.

## Performance

Cold start medians use the [12 individual runs](vm-26.12.08-1/cold.csv).
The separate original checkpoint restore reached qstat in 291.672 s.

| Median | Official 23.06.06 | Hardened | Compat |
|---|---:|---:|---:|
| Authenticated qstat (s) | 297.25 | 310.97 | 305.11 |
| MoM registration verified (s) | 300.99 | 314.67 | 309.00 |
| Internal job recovery (s) | unavailable | 299.66 | 293.93 |
| History enumeration and sample checks (s) | 3.910 | 3.829 | 3.806 |
| Server process VmHWM (MiB) | 2,507.85 | 2,517.98 | 2,518.06 |

Hardened took 5.87 s longer to reach qstat than compat (+1.92%).
The ranges overlap (302.512–313.807 s and 302.815–311.033 s).
Four runs per profile under QEMU TCG give insufficient evidence of
a consistent performance advantage. Keep hardened as the default.

| Single operation (s) | Hardened | Compat |
|---|---:|---:|
| First service start after fresh install | 47 | 43 |
| Upgrade including preflight, RPM transaction and startup | 625.896 | 629.270 |
| First service start within upgrade | 608 | 611 |
| Downgrade including preflight, RPM transaction and startup | 629.388 | 638.036 |
| First service start within downgrade | 609 | 618 |
| Dump, restore and comparison | 163 | 166 |

On upgrade, two successive server processes each loaded all 220,007 jobs.
Both downgrades ended on the same vendor binaries. The
[cold start probe](../tests/vm/recovery.py) timed a single PBS start
through the first successful owner query and a new MoM registration.
Guest OS boot time was excluded. Each of two waves used six independent
overlays, swapping downstream CPU assignments between waves. Host caches
were retained. These timings cannot predict production downtime.

## Inputs and verification

The 2026-12-21 UTC [VM rehearsal](../tests/vm/README.md) completed on
39 disposable guests, each with 4 vCPUs, 12 GiB RAM, SELinux enforcing,
PostgreSQL 10.23 and PBS schema 1.5.0. Single guests had loopback only.
Each controller and execution pair shared a private socket. Four initial
QEMU launches blocked before guest boot were excluded.

The supplied Rocky 8.8 ZIP had SHA-256
`a4800110f7369ff35f17b401026e119a097e407637e32c2f29a85ffbc80d58cc`.
All nine RPMs matched the [vendor manifest](../rpm/rocky88.json).
The [signed release](https://github.com/cpos-hpc/openpbs/releases/tag/26.12.08-1)
used commit `aa1bc3a9d41d37206dad0cc1e4d975c2e896a631`.
The signed checksum manifest and the two sets of server, devel, execution
and client RPMs passed verification against primary key fingerprint
`BAE196D407515C80B0136420501917137530818E`. No RPM was rebuilt or
recovery optimization applied.

To check the recorded client medians and rollback outcomes, run this
Python snippet from the repository root.

```python
import csv
import json
from pathlib import Path
from statistics import median

data = Path("packaging/docs/vm-26.12.08-1")
summary = json.loads((data / "summary.json").read_text())
with (data / "cold.csv").open(newline="") as stream:
    trials = list(csv.DictReader(stream))
for profile in ("official", "hardened", "compat"):
    runs = [row for row in trials if row["profile"] == profile]
    assert len(runs) == 4
    seconds = median(float(row["qstat_s"]) for row in runs)
    assert seconds == summary["cold"][profile]["qstat_s"]["median"]
    print(profile, seconds)
for profile in ("hardened", "compat"):
    assert summary["scenarios"][profile]["down"]["native_offline"] == "LOST"
```
