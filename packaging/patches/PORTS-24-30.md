# CPOS downstream ports for issues 24–30

These changes are in Git. Keep them out of the RPM patch series. At review,
CPOS develop was `b0f234fddb371732305a4d327f5c9bdc190ac926` and upstream
master was `cd7ab5edaf03dcac2f1cb9e2f42d75eb117d468a`. Neither contained
equivalent implementations. The CPOS differences in mom_main.c and fifo.cpp
were unrelated. The code remains under the [OpenPBS licence](../../LICENSE)
(AGPL-3.0-or-later for the open source distribution). Original authors and
commits follow. Recheck these dispositions at each upstream sync.

| Issue | Source and disposition | Downstream commits in application order |
|---|---|---|
| 24 | Brian R. Toonen, [Argonne](https://github.com/argonne-lcf/openpbs/commit/d3ccc972ec15690d475290045cfc0197a91ecdeb). Keep the index and errors across callbacks. Skip [existing range and dedup ownership changes](https://github.com/argonne-lcf/openpbs/commit/e82c0af77f86018bb3d1b9c4ca17a7b2a88bcfe4). | `0abcfe3ea41e0954d04892568c4de0b68e22f551`, `0849ddb9447f177b82ab8dc9641af66de260feb4` |
| 25 | Václav Chlumský, CESNET [count](https://github.com/CESNET/openpbs/commit/538828226829334189e2b4ccafa2098743d971dc) and [cleanup](https://github.com/CESNET/openpbs/commit/a736864fe8248801655c096be17124bbcc652945). Unwind partial copies and initialize detached links. | `038e8d44f269845dfae7ec67970fcda3238272b4`, `fa8294e746dc520469d5742ce164718fe063a2ab`, `9337b77c502cdb6dc64c4cb2af3162429dea4009` |
| 26 | Václav Chlumský, [CESNET](https://github.com/CESNET/openpbs/commit/1ec1011740383a6b11190878dc401b06bbc144fb). Keep the parent and reason local across remote retry, blocking reply and accounting. | `616931d3fe3286b9075ceb82b785059ec38a200d`, `32ec3a88878fe2cd808aa4bb75f56d0a4543de3b` |
| 27 | Václav Chlumský, CESNET [persistence](https://github.com/CESNET/openpbs/commit/69584795f40239ac51b893f5bc7dbfc9e18c7939) and [safe stop](https://github.com/CESNET/openpbs/commit/9e2fbfae8e1a480f8113121dc1e5801ff1f48213). Linux preserve mode only for the new stop control. | `9a73fbfcd227990704c488bc6aa6955a4e4af08e`, `1bb8bdebab6210434346b129dbd1a1eea8d6fb7d` |
| 28 | Václav Chlumský, [CESNET](https://github.com/CESNET/openpbs/commit/f2518bdc88e866e01813ba40d020be7005e77bf3). Distinguish predictions and decisions, retain original levels and cap allocation text at 1024 bytes plus marker. Confirm execution independently against server/MoM and accounting. | `a40e44f954d78cf4ec6f2ab9a1ac25c1770498b2` |
| 29 | Brian R. Toonen, [Argonne](https://github.com/argonne-lcf/openpbs/commit/8f2196942ac4e8066ce71df1f6088cfc36c1cb43). Reuse PBS lists for hash buckets. No uthash import or [uthash notice patch](https://github.com/argonne-lcf/openpbs/commit/83fa3ee8b7bbd39b3984b43b739098d1758e7453). | `ce8571594bf2d7ea6a872f80ef067be1c0974f18` |
| 30 | fas-devbot, co-author Claude Code, [SavantEnvs](https://github.com/SavantEnvs/openpbs/commit/ab5a8b371446031736d745d79912250d2d441535). The source LICENSE matched ours byte for byte. Adapted the self-test and memory transport only. | `27be755d1fcb3ceff1d29d2b65dcae7b4efe2a61` |

Shared fixtures and PTL updates for 27 and 28 are in
`88fd35192f270dc3ebc304151b04227a033f3165`. For a source rollback, revert
the affected commits newest first, including dependent tests. Revert the
shared test changes selectively if retaining other ports. Rebuild all
components together. Keep a cold spool and database backup and follow the
[restore rehearsal](../docs/ROLLBACK.md) for installed candidates.

## MoM operation in a disposable Linux cluster

Start the test MoM directly with `PBS_MOM_SAFE_STOP=1` in its launch
environment and `-p`. Mock mode and ordinary startup retain the old USR1
behavior. Keep systemd and cgroups v2 service units unchanged. Verify the
supervisor cannot kill the job cgroup or auto-restart the process. Offline
the node administratively and prevent new dispatch before the request.

Send SIGUSR1 to the verified MoM PID only. The handler toggles a flag.
The main loop waits for incoming transfers, pending child work, multi-node
jobs, sisters and jobs outside the stable single-node running state. Send
SIGUSR1 again while pending to cancel. After 300 monotonic seconds the next
loop check cancels the request and continues serving. Check the log and PID
before assuming completion. SIGTERM retains killing behavior.

On a non-killing exit the MoM attempts a full save of running and suspended
jobs. Check for save errors. Restart with `-p`. The existing fixed-size
extended job area carries the running timestamp and start time. Only a
matching start time and surviving running session leader allow a positive
gap to be added once to saved usage. A missing leader can undercount a
session with surviving children. A session ID alone cannot exclude PID reuse.
Suspensions and hook-owned usage get no new gap. Legacy missing-resource
recovery remains separate. Compare session, attempt, allocation, cgroup
membership, usage and accounting before enabling dispatch. Remove the
environment setting on the next launch to disable safe stop. Drain before
downgrade and reconcile offline state separately under issue 1.

## Local evidence and reproduction

Run from a clean checkout on Rocky 8.10 x86_64 with build dependencies.

```sh
./autogen.sh
build=$(mktemp -d)
src=$PWD
(cd "$build" && "$src/configure" && make -j6)
bash packaging/tests/ports/run.sh "$build"
bash packaging/tests/hook-cache.sh "$build"
CC=clang timeout 600 bash packaging/tests/parsers/run.sh
```

GCC 8.5.0 built the server, scheduler, MoM and Python modules. All five
standalone fixtures passed. They check the final deletion signal, per-ID
errors and index cleanup, ordinary and oversized registration reasons and
moved targets, walltime recovery, safe-stop transitions and bounded
per-event allocation formatting. One run took 12.7 ms for 100,000 allocation
formats with an in-memory log sink. This excludes vnode construction, I/O
and scheduler cycle costs.

The cache experiment used CPython 3.6.8, GCC 8.5.0 and `-O2`. Each round
creates mutable dictionaries and resource strings, looks up every key in
reverse order, then releases entries. Measurements in seconds are illustrative.

| Objects × rounds | Method | Total | Construction | Lookup | Peak KiB |
|---|---|---:|---:|---:|---:|
| 8 × 10000 | list | 0.011763 | 0.009266 | 0.000559 | 8708 |
| 8 × 10000 | index | 0.012048 | 0.009447 | 0.000432 | 8708 |
| 8192 × 5 | list | 0.547736 | 0.009067 | 0.537076 | 11960 |
| 8192 × 5 | index | 0.011932 | 0.009626 | 0.000698 | 12352 |

The small case cost about 29 ns more per round in this run. Both versions
allocate one C entry per object (80,000 or 40,960 total), growing from
72 to 96 bytes, plus 48 KiB of static bucket heads on x86_64. This counts
cache entries only. The insertion list owns the references. Bucket links
are removed before decref on load and teardown. Duplicate keys retain
first-match order, and mutation and unset preserve identity. The fixture
repeats identity checks across interpreter initialization. These measurements
do not estimate cold recovery or end-to-end hook performance.

The parser gate uses a temporary Git archive and separate builder image
on Rocky 8 hardened. Clang 22.1.8 with `-O1 -g -fno-omit-frame-pointer
-ffunction-sections -fdata-sections -fsanitize=address,undefined
-fno-sanitize-recover=all` passed 157 checks with leak detection enabled.
Valid parsers return success with expected values. Invalid attributes,
select chunks, CLI ranges and short DIS frames must fail. Invalid sequence
counts return zero. Unknown encoding returns the list count or one for a
nonempty detached chain, zero for empty, -1 for failed allocation and -2
for null input. The binary has a 30-second limit. A timeout, failed
assertion or sanitizer finding blocks CI. Preserve logs and reproduce
locally before promotion. `SANITIZE=0` is for local comparison only.

### Rocky RPM check

A separate clean clone of `88fd35192f270dc3ebc304151b04227a033f3165`
passed `make -C packaging check all JOBS=6` with the Rocky 8.10 local
bubblewrap builder, source audit, package verification and SHA-256 checks.
The unchanged 26.12.08-1.hardened.el8 version is for testing only. The
nine binary RPMs and one SRPM use release flags. Parser fixtures under
packaging are excluded from Source0. The first sandboxed build could not
download libtool-ltdl-devel. The retry used the existing signed dependency
check. Local leak checks ran outside the ptrace sandbox.

| Output | SHA-256 |
|---|---|
| Source0 | `b78cc41a9da126728329bf48b0021be22b9940b5f93bd2c3cbceddd0e1e837bc` |
| SRPM | `c21a616afeb2d31d39b4bdbd6adf8bcdebd1eaed3694ea871e232c53d70bb634` |
| Server RPM | `f5cb7aac6a04c7a23f6253d3d802527c56886e4968e76a6c6c4110c22754db94` |

Local Python suites passed 30 cgroups v2, 7 attempt-accounting,
9 release, 4 VM report and 3 recovery tests. PTL files passed syntax
checks. No VM or PTL execution is implied by these unit tests.

## Outstanding release gates

Run the [issue 1 matrix](https://github.com/CPOS-HPC/openpbs/issues/1)
and [release checklist](../docs/RELEASE-CHECKLIST.md) on immutable candidate
artifacts. No live PBS services were tested here. Verify qdel and arrays,
job history and JSON compatibility, remote dependencies and accounting,
MoM shutdown/crash/reconnect with suspended and multi-node jobs and cgroups,
scheduler cycle overhead and predictions versus actual start records,
and server/MoM hook failures and interpreter recycling. Include stock and
mixed versions, both profiles, supported Rocky/Python builds and rollback.
