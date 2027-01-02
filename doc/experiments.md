# Experiments

Measurements behind design decisions. Each entry states the hypothesis,
what was measured, and what it showed. Host for all entries: Linux x86-64,
24 cores, release builds unless noted (Blood pinned at
0.0.25 for older entries, 0.0.20 for the earliest ones).

## Blood 0.0.30 benchmarks

How does bpython compare with an optimized CPython 3.12.16 build, and
does the same four-thread program finish sooner on four physical cores?

We tested bpython `d7fe16d` on Ubuntu 26.04.1 x86-64 with an Intel Core
Ultra 9 285K. We built CPython from tag `v3.12.16` with GCC 15.2 and
`./configure --enable-optimizations`. Both bpython builds used Blood 0.0.30
and LLVM 21. The profile-guided optimization (PGO) build used the standard
training snippet in `tools/pgo.sh` without a virtual environment. LLVM
reported 1,462 live functions without profiles and no stale functions.

Run from the repository root with that CPython on `PATH`. Choose CPU IDs
that correspond to distinct performance cores on your host.

```sh
blood build --release -o bpython
sh tools/pgo.sh bpython-pgo
for cores in 2 2-5; do
    for exe in bpython bpython-pgo; do
        taskset -c "$cores" python3.12 tools/bench.py --rounds 21 \
            --bpython "./$exe"
    done
done
```

The runner warms up each interpreter once per workload, then alternates
bpython and CPython for 21 rounds. Times include process startup and
`import site`. Each ratio divides median CPython time by median bpython
time. Values above 1.00x favor bpython. The earlier [comparison][old-bench]
used a launcher linked to Ubuntu's CPython 3.12.3 library on another core.
The change of reference prevents attributing differences to Blood alone.

[old-bench]: #interpreter-specialization-and-standard-codecs

### One core

The compute mean covers the seven workloads from `dict_list` through
`fib_rec`. Startup, compilation and threading appear separately.

| Workload | Release | PGO |
|----------|--------:|----:|
| `startup_py` | 0.74x | 0.79x |
| `startup_pyc` | 0.75x | 0.81x |
| `compile_100fn` | 0.78x | 0.84x |
| `mt_4threads` | 0.84x | 0.85x |
| `dict_list` | 0.90x | 0.94x |
| `str_fmt` | 0.79x | 0.86x |
| `gen_itertools` | 0.91x | 0.93x |
| `int_loop` | 1.25x | 1.26x |
| `oop_dispatch` | 0.71x | 0.73x |
| `float_math` | 0.94x | 0.95x |
| `fib_rec` | 0.67x | 0.71x |
| **Compute geometric mean** | 0.86x | 0.90x |

### Four threads on one and four cores

Each of four Python threads sums 300,000 masked integers into a local
variable. The program checks the combined result after joining the threads.
The plain release completed this fixed amount of work 1.86x as fast
on four cores as on one. The CPython columns give the separate reference
medians for each comparison. All times are in milliseconds.

| Cores | Release | CPython | PGO | CPython |
|------:|--------:|--------:|----:|--------:|
| 1 | 30.41 | 25.59 | 29.78 | 25.29 |
| 4 | 16.38 | 25.89 | 20.11 | 26.04 |

We repeated just `mt_4threads` on four cores, then one, rotating the order
of all three executables for 63 rounds after a warmup. Four-core medians
were 16.28 ms for release, 15.51 ms for PGO and 25.89 ms for CPython.
The parallel speedup held, but the ranking of the two bpython builds
reversed. This workload gives no consistent advantage to either build.
It spends little time updating shared objects.

## NumPy extension loading

Can a stock NumPy 2.6.0 wheel load its core extension? Install the Linux
x86-64 wheel in a CPython 3.12 virtual environment. From the repository
root, set `VIRTUAL_ENV` by activating that environment and run

```sh
export PYTHONPATH="$VIRTUAL_ENV/lib/python3.12/site-packages"
python tools/check_numpy.py --symbols
./bpython tools/check_numpy.py --symbols
```

The probe uses GNU `nm` to count distinct Python symbols imported by
`_multiarray_umath` and checks their visibility in the running process.
It also imports NumPy and checks array creation, slicing, addition and
reduction. An import failure exits with a nonzero status.

| Interpreter | Symbols resolved | Import and array checks |
|-------------|-----------------:|-------------------------|
| CPython 3.12.16 | 325/325 | pass |
| bpython `5ee06bf` | 110/325 | import fails |
| bpython `a27004a` | 273/325 | import fails |
| bpython `ab41f89` | 283/325 | import fails |
| bpython `bd7c1d2` | 325/325 | pass |

The checks exercise an integer array, a reshape, a negative stride,
addition, conversion to nested lists and a reduction. Since `fee050d`,
the runtime also passes the extended probe for writable reversed views,
floating-point scalars and seeded output from both `default_rng` and
the legacy random generator on the same wheel. The symbol count covers
only `_multiarray_umath`. A separate scan found no unresolved Python
imports across all 20 shared objects in the wheel.

### NumPy test outcomes

On Linux x86-64, bpython `13f91dd` and CPython 3.12.16 agreed on every
test ID in the unmodified cp312 wheel. Each interpreter ran all 55,320
collected tests in one pytest invocation, with no selection filters.
The table counts pytest outcomes separately, including the two tests
marked as expected failures that passed on both interpreters.

| Interpreter | Passed | Skipped | XFAIL | XPASS | Failed or errored |
|-------------|-------:|--------:|------:|------:|------------------:|
| CPython 3.12.16 | 53,021 | 2,247 | 50 | 2 | 0 |
| bpython | 53,021 | 2,247 | 50 | 2 | 0 |

The comparison used pytest 9.2.0, Hypothesis 6.179.0, Meson 1.13.1,
Ninja 1.13.2 and the same CPython 3.12 development headers and
`_testbuffer` extension. The headers and pkg-config metadata must be
visible to the native compiler and Meson. Run from a clean temporary
directory with the virtual environment active and `BPYTHON` set to the
absolute path of the release binary. Put the directory containing
`_testbuffer` on the search path for both interpreters.

```sh
site="$VIRTUAL_ENV/lib/python3.12/site-packages"
export PYTHONPATH="$site:$TESTBUFFER_DIR"
export PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 PYTHONDONTWRITEBYTECODE=1
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
for exe in "$VIRTUAL_ENV/bin/python" "$BPYTHON"; do
    "$exe" -m pytest -c /dev/null --rootdir=. -p no:cacheprovider \
        --disable-warnings --tb=short -v "$site/numpy"
done
```

The largest iterator case builds a list with 2³¹ entries. The bpython
process reached about 50 GiB resident memory on this host. Available
memory, CPU features and optional packages affect which tests run.
For example, adding Cython 3.3.2 and the C++ headers enabled 28 more
cases across `_core/tests/test_cython.py` and `random/tests/test_extending.py`.
Both interpreters passed all 28 in a separate run. Three cases still
required a newer Python, CFFI or Numba. With Cython available,
`_core/tests/test_limited_api.py` also passed all 56 subtests covering
C and Cython builds for different Python and NumPy API targets. Pytest
counts these under one test ID in the table above.

## Marshal numeric identity

Can data loads preserve independent numeric objects without slowing code
loading? Eight alternating pairs on one pinned core compared release
builds before and after the decoder change. Each probe timed repeated
`marshal.loads` calls on a fixed payload with `time.process_time()`.
The table shows median CPU time relative to the original decoder.

| Payload | Loads per run | CPU time ratio |
|---------|--------------:|---------------:|
| Compiled `tools/gen.py`, without the pyc header | 1,200 | 0.94 |
| Version 4, `(257, 1.25) * 100` | 12,000 | 0.71 |
| Version 2, `(10, 1, 4, 55) * 40` | 12,000 | 0.70 |
| Version 2, `(257, 1.2345, -50000) * 200` | 4,000 | 2.53 |
| Version 1, `(1.25, -400.5) * 60` | 4,000 | 1.42 |

Code constants keep immediate values. The slow cases allocate a distinct
object for each uncached number. Version 4 can share a box through a
backreference. A stream with many independent values still pays the
allocation cost, regardless of format version.

## Decimal arithmetic and exponent limits

Can we preserve rounding signals without slowing common arithmetic by
more than 2%? At `716f856`, the full upstream Decimal suite ran 718 tests
with 15 skips and no failures. Run
`python3.12 tools/run_cpython_tests.py test_decimal` to enable all IBM
arithmetic vectors. Without the decimal resource, the suite samples them.

We compared plain release builds of `1879b45` and `716f856` on Ubuntu
26.04 x86-64 with Blood 0.0.29. Both ran on core 8 with bytecode caching
off. Each process timed 150,000 iterations after constructing the
operands. The table shows the median change in elapsed time across
14 pairs with alternating order. Negative values indicate less time.

| Decimal expression | Change |
|---|---:|
| `1234.56 + 7` | -10.30% |
| `1234.56 // 7` | +1.14% |
| `1234.56 / 7` | -19.78% |
| `1234.56 / 8` | -54.15% |
| `((123.4 + 9.87) * 123.4 / 9.87).quantize(0.01)` | -14.77% |

Division keeps guard digits until the rounding position is known. Blood's
wide multiplication forms powers through 10^38 in at most two limbs.
Same-sign addition aligns small scale differences directly. These
measurements cover only the five expressions above.

## Compiler and native module costs

Do the optional AST fields, callback guards and native conversions stay
within the 2% elapsed time budget? We compared plain release builds of
`a6fbacc` and `4617376` with Blood 0.0.29 on Ubuntu 26.04 x86-64.
Both ran on core 0. Each process ran its workload once before timing.
Order alternated within pairs. We discarded the first two pairs and
report the median of the next 30 ratios. Negative values mean less time.

| Work per sample | Change |
|---|---:|
| Compile 100 simple functions 30 times | -5.22% |
| 5,000 Decimal additions, multiplies, divides and quantizes | -42.24% |
| 50,000 integer dumps through one file-backed Pickler | -58.60% |
| 5,000 SQLite queries with trace and progress callbacks | +0.20% |
| 20 local TLS handshakes with a client message callback | -0.23% |
| 80 pairs of BLAKE2b and BLAKE2s digests of 64 KiB | -14.05% |

The Decimal loop evaluated `((a + b) * a / b).quantize(c)` with inputs
`123.4`, `9.87` and `0.01`. Counting digits from bit length avoided many
temporary strings. The Pickler used an in-memory file. Looking up its
optional reducer directly avoids constructing an exception for every
missing hook. These measurements cover only the operations listed.

At `d2391ac` we also compared 41 pyperformance variants with
`a6fbacc`. Eight alternating pairs per variant flagged four slowdowns
above 2%. We confirmed those four with 20 pairs and repeated them with
20 pairs at `4617376`. Both builds in each pair used the same core and
loop count. Each worker warmed up once and supplied the median of three
timed values. The table reports the median of paired elapsed time ratios.

| Variant | Before | After |
|---|---:|---:|
| `base16_small` | +3.32% | -1.47% |
| `base64_small` | +22.80% | -10.96% |
| `urlsafe_base64_small` | +16.27% | -3.62% |
| `telco` | +11.13% | -5.55% |

Exact bytes now bypass buffer acquisition. Decimal addition can skip
alignment for equal scales and signs. Finalization returns early when
the context needs no rounding, clamping or exponent adjustment.

## Linear callback references

Does pinning callback references with a linear guard stay within the
2% budget? Against `284fb1d`, release builds with Blood 0.0.29 on
Ubuntu 26.04 on core 0 gave these median changes in elapsed time.

| Work per sample | Change |
|---|---:|
| 50,000 integer dumps through one file-backed Pickler | +0.50% |
| 5,000 SQLite queries with trace and progress callbacks | -0.15% |
| 20 local TLS handshakes with a client message callback | +0.16% |

Each process warmed up once before timing. We discarded two pairs,
then alternated interpreter order for 30 pairs per workload. The median
of the paired ratios stayed within budget for all three workloads.

## Interpreter specialization and standard codecs

Can bpython reduce the cost of recursive calls and method dispatch while
keeping each other workload within 2% of the plain release at `18461a1`?
The candidate is `0afc2bd`. Both builds use Blood 0.0.29 on Ubuntu 26.04,
Intel Core Ultra 9 285K, with turbo and frequency scaling enabled.

### Comparison with CPython

This comparison uses the ratio of median
whole-process times, CPython divided by bpython. The reference is a
launcher calling `Py_BytesMain` in Ubuntu's CPython 3.12.3 shared library.
The following commands use a compatible Python 3.12 executable on Linux.

```sh
blood build --release -o bpython
sh tools/pgo.sh bpython-pgo
taskset -c 0 python3.12 tools/bench.py --rounds 21 --bpython ./bpython
taskset -c 0 python3.12 tools/bench.py --rounds 21 --bpython ./bpython-pgo
```

PGO used LLVM 21 and the script's standard training snippet without the
optional virtual environment. LLVM reported incomplete coverage and no
stale functions. Other jobs ran on separate cores during these tests.
The `mt_4threads` result measures four threads sharing one core. Changes
in host OS, reference executable and affinity limit comparisons with
the [historical baseline](perf-baseline.md).

After the other suites finished, we repeated the call workloads on core 0.
We discarded a warmup round, then rotated and reversed the order of the
four interpreters over 64 rounds. Each cell is median elapsed time in ms.

| Workload | `18461a1` | `0afc2bd` | `0afc2bd` PGO | CPython |
|---|---:|---:|---:|---:|
| `oop_dispatch` | 16.81 | 15.67 | 15.19 | 15.23 |
| `oop_dispatch_fn` | 16.19 | 15.01 | 14.42 | 13.49 |
| `fib_rec` | 23.71 | 17.22 | 16.38 | 15.64 |

Method dispatch is close to parity at module scope. Moving the loop
inside a function exposes a larger gap. Recursive calls still cost more
than in CPython even when an integer guard can return without a frame.

### Regression checks against the previous release build

For each workload we took the median of paired candidate/base time
ratios. Each row in the aggregate carries equal weight. Negative changes
mean less elapsed time. The 2% target applies to each workload median.

| Suite | Workloads | Geometric mean change | Largest slowdown |
|---|---:|---:|---:|
| Whole process | 23 | -2.75% | `gen_itertools` +0.65% |
| pyperformance | 41 | -10.62% | `base16_small` +1.51% |

- **Whole process.** Switching cores immediately before running the
  candidate consistently charged it for cold starts. The controlled run
  used identical executable names and stdlib copies. On each of cores
  0, 2, 4 and 6, we discarded two warmup pairs per workload, then timed
  24 pairs in alternating order. Across 96 pairs, `oop_dispatch` took
  9.12% less time and `fib_rec` took 30.56% less.
- **pyperformance.** We ran the 28 programs selected by
  `tools/bench_perf.py` directly with pyperformance 1.14.0 and pyperf
  2.11.0. Each variant used eight alternating worker pairs with the same
  loop count and core per pair. Each worker supplied a median of three
  timed values after one warmup. Separate programs ran concurrently.
  Startup is excluded. The standard Base64 codecs cut `base64_large`
  time by 96.62%. Excluding that variant, the other 40 averaged 3.00%
  less time. Plain and PGO builds of `0afc2bd` matched CPython byte for
  byte on 100 KiB inputs and three sizes around 1 MiB covering all
  padding lengths.

## Cost of typed IDs, methods and linear guards

With Blood 0.0.29, the target was at most 2% overhead for stronger
checks. We alternated the original and changed release binaries on the
same six CPUs. After one warmup, we compared median elapsed times over
21 runs of each of the seven compute workloads in `tools/bench.py`,
`mt_4threads` and `compile_100fn`.

The geometric mean of the nine time ratios was 1.000. The largest
increase was 3.6% for `compile_100fn`. A longer check of that workload
alone gave 6.034 ms before and 6.125 ms after over 151 runs (+1.5%).
These measurements cannot establish a hard bound on individual runs.

In isolation, linear lock guards gave a geometric mean ratio of 0.993.
For the pickle reader, 10,000 calls to `pickle.load` on fresh `BytesIO`
streams took 32.00 ms before and 31.56 ms after (31-run medians).

### Full-suite follow-up

The nine-workload check missed regressions elsewhere. Against `3a3d693`,
the geometric mean elapsed time across 41 pyperformance variants rose
1.44% at `1e3d3b1`, with 12 variants above the 2% budget. After changes to
reference counting, list slice storage, tuple unpacking, hex decoding and
positional calls, the same aggregate fell 4.46% below the base at
`ae0617c`. The initial run used 12 worker pairs per variant. The follow-up
used six or twelve, plus 20 more for Django and Richards. Django's pooled
slowdown was 1.90%, with 2.12% in the extra pairs alone.

Across the 23 whole-process workloads, the geometric mean fell 3.35%
against the same base. Each workload used the ratio of the two medians
over 51 alternating pairs. Folding short tuple construction and unpacking
into `SWAP` helped `op_swap`, which took 39.56% less time.

## Compiler and local string growth

Quadrupling the input exposed repeated scans and copies. On increasing
the number of definitions, assignments or handlers from 2,000 to 8,000,
`tools/check_compile_scaling.py` measured growth of 16.9×, 19.4× and
17.1× respectively. Indexing the lookups reduced those ratios to 4.3×,
4.1× and 5.1×. The check takes the median of three compilations.

Increasing local string appends from 20,000 to 80,000 gave 15.2×
growth in `tools/check_string_scaling.py`. Reusing spare capacity when
the local and stack own the only references reduced growth to 3.9×.

## Dispatch by `match` is fast enough for an eval loop

- **Hypothesis:** a `match` on a byte opcode inside a `loop` compiles to a
  jump table with no per-instruction overhead worth avoiding.
- **Method:** a six-instruction stack loop, 100M iterations (600M
  dispatches).
- **Result:** 229 ms, about 0.38 ns per dispatch.
- **Conclusion:** use `match` dispatch. Threaded code is not available in
  safe Blood and is not needed at this stage.

## An atomic word array is a workable shared heap

- **Hypothesis:** relaxed atomic loads and stores on `Vec<Atomic<u64>>`
  cost close to plain memory, and the array can be shared by forked tasks.
- **Method:** 200M iterations of "increment a refcount-like cell behind a
  threaded-mode gate, then read it through a function that can fail",
  against the same loop on a plain `Vec<u64>`. Then five OS threads doing
  the same on shared cells, started dynamically by a supervisor task that
  receives requests on a channel.
- **Result:** 96 ms atomic against 45 ms plain. The threaded run used
  4.9 s of CPU in 1.0 s of wall time. A `2^30`-word array (8 GiB virtual)
  allocates instantly; pages commit lazily.
- **Conclusion:** word memory is the heap. Failure propagation with
  `fails` and `?` is cheap enough to use everywhere. Threads can be
  started from deep in the interpreter by messaging a supervisor.
- **Limitation:** the loop is trivial; real overhead on object-heavy code
  is not measured yet.

## Compile time does not constrain code size

- **Hypothesis:** a program the size of the planned interpreter builds
  fast enough for an edit-build-test loop.
- **Method:** a generated 94k-line program of interdependent functions
  using the word-memory accessors.
- **Result:** `blood check` 0.8 s, dev build 1.2 s, release build 1.4 s
  wall (17 s CPU).
- **Conclusion:** keep one package and generated dispatch tables; no need
  to split for build speed.

## Language limits found by probing

- Native stack overflow is a SIGSEGV, not a catchable failure, so
  recursion depth is counted explicitly.
- A function pointer type cannot carry `needs` or `fails`, and a `const`
  array of function pointers is refused. Natives are dispatched by
  generated `match`.
- An enum payload cannot be mutated in place.
- A bundle of shareable service layers works in `needs` and inside
  `fork`; `std.sys.Host` includes services that are not shareable.
- Cross-compiling to `linux-arm64` and running under `qemu-aarch64-static`
  works out of the box.

## Milestone 1 conformance progression and stdlib import matrix

- **Hypothesis:** landing weakrefs, Round 2 core types (`float`/`complex`,
  formatting, `bytes`/`bytearray`, codecs, `ExceptionGroup`/`except*`),
  the PEP 442 cycle collector, `structseq`/`sys.implementation`, Round 3
  modules (`_collections`, `_functools`/`_operator`, `_typing`,
  `itertools`), and core stdlib blockers (`_string`, `time`, `math`,
  `posix`, `_io`) unlocks CPython's unmodified `stdlib/` modules without
  regressions.
- **Method:** run `nice blood test` and `python3.12 tools/difftest.py`
  after each bisectable commit, then probe importing 33 stdlib and native
  modules under `./bpython`.
- **Result (differential tests passing / total, 0 regressions throughout):**
  - Baseline (`f537cb7`): 320 unit, 198 / 1366 difftest
  - `+ weakref` (`b41f2eb`): 320 unit, 201 / 1368
  - `+ float/complex` (`beae11f`): 337 unit, 230 / 1368
  - `+ formatting` (`97a48c5`): 337 unit, 298 / 1374
  - `+ bytes/bytearray` (`4270dfd`): 339 unit, 343 / 1374
  - `+ codecs` (`690a7de`): 368 unit, 353 / 1381
  - `+ exceptions/except*` (`65edd46`): 405 unit, 371 / 1381
  - `+ cycle collector/gc` (`13c8fd1`): 405 unit, 400 / 1382
  - `+ SimpleNamespace/structseq/sys.implementation` (`d711efd`): 405 unit,
    402 / 1383
  - `+ _collections` (`9bfe9a2`): 405 unit, 403 / 1384
  - `+ _functools/_operator` (`f17ddcf`): 405 unit, 406 / 1386
  - `+ GenericAlias/UnionType/_typing` (`b7ae71f`): 405 unit, 429 / 1387
  - `+ itertools/bltin_iter` (`9c444f9`): 405 unit, 472 / 1389
  - `+ _string` (`dce514e`): 405 unit, 473 / 1390
  - `+ time` (`4d591bc`): 405 unit, 480 / 1391
  - `+ math` (`e2baf79`, max 1.00 ULP over 198 transcendental inputs):
    405 unit, 491 / 1392
  - `+ posix` (`96ab720`): 405 unit, 495 / 1393
  - `+ _io` (`9f4a48c`): 405 unit, 512 / 1394
  - `+ fresh-eyes review fixes`: 405 unit, 519 / 1394 (complex formatting,
    GC/refcount/reentrancy, structseq caching, `_io` bounds)
- **Stdlib import probe at `9f4a48c`:** 23 of 33 probed modules import
  cleanly (`types`, `weakref`, `gc`, `sys`, `math`, `time`, `posix`,
  `os`, `os.path`, `io`, `_io`, `_string`, `itertools`, `_collections`,
  `_functools`, `_operator`, `operator`, `_typing`, `abc`, `copy`, `stat`,
  `genericpath`, `posixpath`). All 10 remaining (`collections`,
  `functools`, `enum`, `warnings`, `re`, `typing`, `string`, `json`,
  `pathlib`, `dataclasses`) first fail on missing `_thread`.
- **Conclusion:** safe Blood (`std.sys.Fs`, `std.os.from_raw`/`into_raw`,
  `std.time`, `std.math`) supports full CPython 3.12 semantics for `_io`,
  `math`, `time`, and core `posix`/`os`; `_thread`, `_codecs`, and `_sre`
  are the highest-leverage next targets for Milestone 2.

## Milestone 2 threading, stdlib unlockers, and source compiler

- **Hypothesis:** adding free-threaded runtime foundations (single-word
  atomic `OB_REF`, object locks, stop-the-world GC, thread-exit cache
  flushing) with native `_thread` over `std.tasks.PoolTasks`, quick stdlib
  unlockers (`errno`, `dir()`, `_abc`, `_codecs`, `MATCH_KEYS`/
  `MATCH_CLASS`), and a full Python 3.12 source compiler in pure safe Blood
  (`src/comp/` + native `_ast` + direct `.py` execution + CLI) unlocks
  real multi-core Python execution and standalone `.py` execution without
  regressing single-threaded VM speed.
- **Method:** run `nice blood test` and `nice python3 tools/difftest.py`
  after each bisectable commit on `updates`, then measure release
  performance (`blood build --release`, without `nice`) against
  `/usr/bin/python3.12` on startup, source compilation, 4-thread compute,
  and the 7 single-threaded compute workloads.
- **Conformance progression (0 regressions throughout):**
  - Milestone 1 baseline (`c462262`): 405 unit, 519 / 1394 difftest
  - `+ free-threaded runtime foundations` (`bc06a10`): 410 unit, 519 / 1394
  - `+ native _thread & OS threads` (`b832d0e`): 410 unit, 530 / 1395
  - `+ errno` (`845fd3a`): 410 unit, 533 / 1396
  - `+ builtins.dir & __dir__` (`518c754`): 410 unit, 544 / 1397
  - `+ _abc` (`5738827`): 410 unit, 545 / 1398
  - `+ _codecs` (`1fd934a`): 410 unit, 552 / 1399
  - `+ MATCH_KEYS & MATCH_CLASS` (`3a2b8de`): 410 unit, 559 / 1400
  - `+ source compiler (AST, lex, _ast, symtable/emit, parse)`
    (`367ff0f`..`9dbd907`): 449 unit
  - `+ compile/eval/exec, direct .py, CLI` (`0d07c8c`): 449 unit,
    656 / 1401
  - `+ fresh-eyes review fixes (MT/stdlib + compiler)` (`49b3389`,
    `a299223`): 450 unit, 657 / 1401 (46.9% of eligible; 6 CPython skips,
    744 failures, 0 timeouts)
- **Stdlib import probe:** `collections`, `functools`, `enum`, `codecs`,
  `_thread`, `errno`, `_abc`, `_codecs`, and `_ast` now import cleanly
  (26 of 33 Milestone 1 probe modules when `os` is loaded, 25 of 33 cold).
  All 7 remaining probe modules (`warnings`, `re`, `typing`, `string`,
  `json`, `pathlib`, `dataclasses`) and 289 of 744 failing tests are now
  blocked on `_sre`.
- **Release A/B performance vs CPython 3.12 (`>1.0x` = bpython faster):**
  - `startup_py` (direct `.py`): 2.13 ms vs 8.41 ms (`3.94x`)
  - `compile_100fn` (compile + run 100 funcs from `.py`): 3.01 ms vs
    10.37 ms (`3.45x`)
  - `mt_4threads` (4 pure-Python OS threads): 21.22 ms vs 48.14 ms
    (`2.27x`, near-linear 4x speedup over single-threaded `int_loop`)
  - `startup_pyc`: 2.43 ms vs 8.55 ms (`3.52x`)
  - `fib_rec`: 175.05 ms vs 48.64 ms (`0.28x`)
  - `int_loop`: 87.20 ms vs 57.42 ms (`0.66x`)
  - `dict_list`: 20.77 ms vs 24.00 ms (`1.16x`)
  - `str_fmt`: 20.18 ms vs 16.99 ms (`0.84x`)
  - `oop_dispatch`: 49.47 ms vs 22.66 ms (`0.46x`)
  - `gen_itertools`: 18.05 ms vs 13.77 ms (`0.76x`)
  - `float_math`: 56.38 ms vs 26.26 ms (`0.47x`)
  - Geometric mean (7 single-threaded compute workloads): `0.60x`
- **Conclusion:** single-word atomic `OB_REF` (non-atomic fast path when
  `G_THREADED == 0`, atomic CAS/add once threads start) eliminates
  cross-thread ownership-transfer leaks while preserving `0.60x`
  single-threaded VM speed and delivering `2.27x` faster 4-thread
  execution than GIL-bound CPython 3.12. `_sre` is the clear #1 target for
  Milestone 3.

## Milestone 3 stdlib expansion, buffer protocol, and VM/core gaps

- **Hypothesis:** landing the PEP 3118/688 buffer protocol + full N-D
  `memoryview`, iterative `_sre` regex VM + `_tokenize`, `_struct`,
  `array`, `_imp`/`marshal`/`_warnings`, `_contextvars`/`cmath`/`_stat`,
  `_signal` (bridged to `std.sys.SignalWatcher`), `atexit`, and core VM
  gaps (`code.co_lines`/`co_positions`/`replace`, `bytes`/`bytearray` `%`,
  `async_generator`, `sys` hooks and `settrace`/`setprofile` gated by
  `t.tracing != 0`) unblocks the entire Milestone 1 stdlib probe, enables
  `./bpython -m unittest` on CPython's `Lib/test/`, and adds zero
  single-threaded compute regression.
- **Method:** run `nice blood test` and `nice python3 tools/difftest.py`
  after every bisectable commit on `updates`, smoke-run CPython 3.12's
  `Lib/test/` via `./bpython -m unittest`, and measure release performance
  (`blood build --release`, without `nice`) against `/usr/bin/python3.12`.
- **Conformance progression (0 regressions throughout):**
  - Milestone 2 baseline (`75c67a6`): 450 unit, 657 / 1401 difftest
  - `+ buffer protocol & memoryview` (`e72b628`): 450 unit, 678 / 1401
  - `+ _sre regex VM & _tokenize` (`796895b`): 450 unit, 712 / 1401
  - `+ _struct` (`fb54aa8`): 450 unit, 714 / 1401
  - `+ array & buffer/memoryview parity` (`236f8ea`): 450 unit, 727 / 1401
  - `+ _imp, marshal, _warnings` (`45d9de8`): 450 unit, 743 / 1401
  - `+ _contextvars, cmath, _stat` (`a57f938`): 450 unit, 746 / 1401
  - `+ _signal with SignalWatcher bridge` (`841be46`): 450 unit,
    747 / 1401
  - `+ code methods, bytes %, async_generator` (`ceda7fc`): 450 unit,
    768 / 1401
  - `+ sys hooks, settrace/setprofile, atexit, review fixes` (`a0ca16f`):
    450 unit, 805 / 1401
  - `+ posix.terminal_size, slice overflow & warnings lock` (`897afc7`):
    450 unit, 806 / 1401 (57.5% of eligible; +149 over Milestone 2)
- **Stdlib import probe:** 32 / 33 Milestone 1 probe modules cold-import
  cleanly (33 / 33 when `os` is loaded, matching CPython's `genericpath`
  circular import), unlocking all 7 previously blocked modules (`warnings`,
  `re`, `typing`, `string`, `json`, `pathlib`, `dataclasses`). On an
  extended 43-module Milestone 3 probe, 41 / 43 cold-import cleanly
  (including `threading`, `queue`, `concurrent.futures`, `logging`,
  `decimal`, `unittest`, `inspect`, `importlib`, `pickle`, `tokenize`,
  `traceback`, `ast`, `dis`, `bdb`, `shutil`, `signal`, `struct`, `array`,
  `contextvars`, `cmath`); only `statistics` and `tempfile` fail on
  missing `_random`.
- **CPython 3.12 `Lib/test/` unittest smoke-run (`./bpython -m unittest`):**
  - `test.test_re.ReTests` + `test.test_array.ArrayReconstructorTest`:
    134 passed, 0 failures, 4 skipped, 3 errors (missing `unicodedata`/
    `locale`) in 0.27 s.
  - `test.test_array` (`ArrayReconstructorTest`, `ByteTest`, `IntTest`,
    `FloatTest`, `DoubleTest`): 226 passed, 12 skipped, 7 failures,
    1 error in 0.11 s (after catching and fixing an `i64` slice-step
    overflow in `array_mod.blood` and `memoryview.blood`).
  - `test.test_struct` import is blocked on `_posixsubprocess` via
    `test.support.script_helper`.
- **Release A/B performance vs CPython 3.12 (`>1.0x` = bpython faster):**
  - `startup_py` (direct `.py`): 2.84 ms vs 8.07 ms (`2.84x`)
  - `compile_100fn` (compile + run 100 funcs from `.py`): 2.69 ms vs
    9.45 ms (`3.51x`)
  - `mt_4threads` (4 pure-Python OS threads): 21.04 ms vs 48.29 ms
    (`2.30x`)
  - `startup_pyc`: 1.95 ms vs 8.20 ms (`4.20x`)
  - `fib_rec`: 115.24 ms vs 33.07 ms (`0.29x`)
  - `int_loop`: 87.34 ms vs 58.83 ms (`0.67x`)
  - `dict_list`: 9.76 ms vs 14.23 ms (`1.46x`)
  - `str_fmt`: 11.50 ms vs 12.40 ms (`1.08x`)
  - `oop_dispatch`: 28.00 ms vs 15.17 ms (`0.54x`)
  - `gen_itertools`: 10.00 ms vs 11.30 ms (`1.13x`)
  - `float_math`: 30.51 ms vs 17.63 ms (`0.58x`)
  - Geometric mean (7 single-threaded compute workloads): `0.73x`
- **Conclusion:** Milestone 3 adds +149 differential tests (657 -> 806)
  with 0 regressions, brings cold stdlib import coverage to 32/33 core
  and 41/43 extended modules, runs 360 unmodified CPython `Lib/test/`
  cases via `./bpython -m unittest`, and maintains `0.73x` single-threaded
  compute geomean (`2.30x` on 4-thread compute, `2.84x`-`4.20x` startup)
  with zero overhead from `t.tracing == 0` and `eval_breaker`. `_random`,
  `_json`, `binascii`, `zlib`, and `_hashlib` are the highest-leverage
  targets for Milestone 4.

## Milestone 4 stdlib wave, stdio, networking, subprocess, and importlib

- **Hypothesis:** adding the full pure-compute & data native module wave
  (`_random`, `_bisect`, `_heapq`, `binascii`, `zlib`, `_hashlib`/`_md5`/
  `_sha1`/`_sha2`/`_sha3`/`_blake2`, `_json`, `_csv`, `_datetime`,
  `_pickle`), rewiring `sys.stdin`/`stdout`/`stderr` to
  `_io.TextIOWrapper`, implementing `select`, `_socket`, and
  `_posixsubprocess` + `posix.pipe`/`waitpid` in pure safe Blood over
  `std.sys`, and bootstrapping CPython's unmodified `importlib._bootstrap`
  at startup reaches 100% cold-import coverage across the extended stdlib
  probe, unblocks `asyncio` and `subprocess`, and keeps startup faster
  than CPython 3.12.
- **Method:** run `nice blood test` and `nice python3.12 tools/difftest.py`
  after every bisectable commit on `updates`, run a 77-module stdlib
  cold-import probe and CPython `stdlib/test/` `-m unittest` runs, and
  measure release performance (`blood build --release`, without `nice`,
  median of 5 runs) against `/usr/bin/python3.12`.
- **Conformance progression (0 regressions throughout):**
  - Milestone 3 baseline (`c768ff7`): 452 unit, 806 / 1401 difftest
  - `+ _random` (`f37d552`): 452 unit, 807 / 1401
  - `+ _bisect & _heapq` (`be030f0`): 452 unit, 809 / 1401
  - `+ binascii & zlib` (`bd18a24`): 452 unit, 814 / 1401
  - `+ _hashlib/_md5/_sha1/_sha2/_sha3/_blake2` (`b387264`): 452 unit,
    821 / 1401
  - `+ _json & _csv` (`00a1abf`): 452 unit, 825 / 1401
  - `+ _datetime` (`91a7d53`): 452 unit, 827 / 1401
  - `+ _pickle` (`1d1e21b`): 452 unit, 826 / 1401
  - `+ stdio TextIOWrapper rewire` (`502456b`): 452 unit, 827 / 1401
  - `+ select & _socket` (`6430fcf`, `b35d577`): 452 unit, 832 / 1401
  - `+ _posixsubprocess, posix.pipe/waitpid, sys.executable` (`39bc834`):
    452 unit, 864 / 1401 (+32 net; 33 newly added to `tests/passing.txt`:
    22 `asyncio` tests and 11 subprocess/unittest/CLI tests)
  - `+ importlib._bootstrap & _bootstrap_external startup` (`ac709c9`):
    452 unit, 869 / 1401 (62.0% of eligible; +63 over Milestone 3,
    0 regressions)
- **Stdlib cold-import probe:** **77 / 77** (100%) modules cold-import
  cleanly, including `random`, `statistics`, `tempfile`, `bisect`,
  `heapq`, `binascii`, `base64`, `zlib`, `gzip`, `zipfile`, `hashlib`,
  `hmac`, `csv`, `datetime`, `select`, `selectors`, `socket`, `ipaddress`,
  `subprocess`, `asyncio`, `urllib.parse`, `http.client`, `email`,
  `secrets`, and `uuid`.
- **CPython 3.12 `Lib/test/` unittest runs (`./bpython -m unittest` with
  `_sysconfigdata` on `PYTHONPATH`):**
  - `test.test_random`: 101 / 101 passed, 0 failures, 0 errors (3 skipped)
    in 0.54 s.
  - `test.test_csv`: 117 passed, 6 skipped, 2 failures, 1 error in 0.02 s.
  - `test.test_binascii`: 68 passed, 1 skipped, 4 failures in 0.01 s.
  - `test.test_zlib`: 60 passed, 4 skipped, 8 failures, 4 errors in 0.51 s.
  - `test.test_select`: 4 passed, 1 skipped, 1 failure in 1.00 s.
- **Release A/B performance vs CPython 3.12 (`>1.0x` = bpython faster):**
  - `startup_py` (direct `.py`, full `importlib` + `TextIOWrapper`):
    3.25 ms vs 9.31 ms (`2.87x`)
  - `startup_pyc`: 3.07 ms vs 8.64 ms (`2.81x`)
  - `compile_100fn` (compile + run 100 funcs from `.py`): 3.68 ms vs
    9.12 ms (`2.48x`)
  - `mt_4threads` (4 pure-Python OS threads): 30.31 ms vs 44.68 ms
    (`1.47x`)
  - `fib_rec`: 29.09 ms vs 15.10 ms (`0.52x`)
  - `int_loop`: 76.78 ms vs 55.70 ms (`0.73x`)
  - `dict_list`: 9.51 ms vs 13.68 ms (`1.44x`)
  - `str_fmt`: 9.91 ms vs 11.53 ms (`1.16x`)
  - `oop_dispatch`: 33.79 ms vs 17.34 ms (`0.51x`)
  - `gen_itertools`: 13.75 ms vs 12.52 ms (`0.91x`)
  - `float_math`: 32.99 ms vs 18.94 ms (`0.57x`)
  - Geometric mean (7 single-threaded compute workloads): `0.78x`
- **Conclusion:** full CPython `importlib._bootstrap` + `TextIOWrapper`
  stdio adds only ~1.0 ms to startup (`3.25 ms` vs CPython's `9.31 ms`,
  still `2.87x` faster), while unlocking 100% of the 77-module stdlib
  probe, the full `asyncio` and `subprocess` stacks, and 869 / 1401
  differential tests with 0 regressions and `0.78x` single-threaded
  compute geomean (`1.47x` on 4-thread compute).

## Milestone 5: Core hardening, FFI system modules, and CPython `Lib/test` harness

- **Hypothesis:** introducing a thin, isolated C11 FFI shim layer under
  `src/ffi/` (linked via `package.blood` `Link` + `extern service` /
  `Host.Live` in `bundle Sys`) unlocks the remaining high-leverage CPython
  stdlib modules (`fcntl`, `mmap`, `_bz2`, `_lzma`, `pyexpat`, `_sqlite3`,
  `_ssl`) alongside pure-Blood `unicodedata` and `_sysconfigdata`, reaching
  100% cold-import coverage across a 111-module stdlib probe and passing
  >1,000 unmodified CPython 3.12 `Lib/test/` unittest cases with zero
  regressions on the differential suite.
- **Method:** implement each module as a logical, bisectable commit on
  `updates` (core hardening + `unicodedata`/`fcntl`/`mmap`/`_sysconfigdata`
  in PR #3; `_bz2`, `_lzma`, `pyexpat`, `_sqlite3`, `_ssl`, and
  `tools/run_cpython_tests.py` in PR #4), verify with `blood check`,
  `blood test`, `tools/difftest.py`, `tools/run_cpython_tests.py`, and a
  111-module cold-import probe, and benchmark release performance (median
  of 5 runs, no `nice`) against `/usr/bin/python3.12`.
- **Conformance progression (0 regressions throughout):**
  - Milestone 4 baseline (`ac709c9`): 452 unit, 869 / 1401 difftest
  - `+ core review fixes, unicodedata, fcntl, mmap, _sysconfigdata`
    (PR #3, `ac0419f`): 452 unit, 875 / 1401 difftest
  - `+ _bz2` (`3bfb5a7`): 452 unit, 876 / 1401 difftest
  - `+ _lzma` (`240ab33`): 452 unit, 877 / 1401 difftest
  - `+ pyexpat` (`3d84992`): 452 unit, 887 / 1401 difftest (+10 `test_pyexpat*`)
  - `+ _sqlite3` (`5a85a87`): 452 unit, 889 / 1401 difftest (+2 `test_sqlite3*`)
  - `+ _ssl` (`3dce6c4`): 452 unit, 890 / 1403 difftest (+`test_ssl_tls`)
  - `+ conformance burn-down, sys.stdlib_module_names, _imp._override_frozen_modules_for_tests`:
    452 unit, **902 / 1403** difftest (64.3%, +33 over Milestone 4, 0 regressions)
- **Stdlib cold-import probe:** **111 / 111** (100%) modules cold-import
  cleanly, now including `bz2`, `lzma`, `sqlite3`, `ssl`, `urllib.request`,
  `http.server`, `unicodedata`, `fcntl`, `mmap`, `sysconfig`, `tarfile`,
  `plistlib`, `xml.dom.minidom`, `xml.etree.ElementTree`,
  `xml.parsers.expat`, `xml.sax`, and `xmlrpc.client`.
- **CPython 3.12 `Lib/test/` harness (`python3.12 tools/run_cpython_tests.py`):**
  1,035 passing cases across 17 unmodified suites:
  - 100% pass (0 fail, 0 err): `test_lzma` (120/120, 1 skip), `test_bz2`
    (100/100, 1 skip), `test_random` (98/98, 3 skip), `test_bisect` (46/46),
    `test_unicodedata` (28/28, 1 skip), `test_select` (5/5, 1 skip).
  - Near-complete: `test_xml_etree` (193/195, 5 skip), `test_csv` (118/120,
    6 skip), `test_heapq` (47/51), `test_pyexpat` (39/44, 1 skip),
    `test_binascii` (68/72, 1 skip), `test_zlib` (60/72, 4 skip),
    `test_mmap` (32/38, 8 skip), `test_fcntl` (5/8, 3 skip),
    `test_sqlite3` (76 pass, 2 skip, 9 fail, 20 err).
- **Release A/B performance vs CPython 3.12 (`>1.0x` = bpython faster):**
  - `startup_py`: 4.19 ms vs 8.76 ms (`2.09x`)
  - `startup_pyc`: 4.08 ms vs 8.92 ms (`2.19x`)
  - `compile_100fn`: 4.55 ms vs 9.32 ms (`2.05x`)
  - `mt_4threads` (300k iters/thread): 36.09 ms vs 38.71 ms (`1.07x`)
  - `dict_list`: 10.25 ms vs 14.32 ms (`1.40x`)
  - `str_fmt`: 11.38 ms vs 13.51 ms (`1.19x`)
  - `gen_itertools`: 11.65 ms vs 12.46 ms (`1.07x`)
  - `int_loop`: 51.41 ms vs 38.53 ms (`0.75x`)
  - `oop_dispatch`: 26.50 ms vs 16.97 ms (`0.64x`)
  - `float_math`: 32.82 ms vs 19.22 ms (`0.59x`)
  - `fib_rec`: 31.93 ms vs 14.87 ms (`0.47x`)
  - Geometric mean (7 single-threaded compute workloads): **0.81x** (+0.03x
    over Milestone 4).
- **Conclusion:** linking the five system C libraries adds ~0.9 ms to cold
  startup (`4.19 ms` vs CPython's `8.76 ms`, still >2x faster), reaches
  111/111 stdlib cold imports and 1,035 passing CPython `Lib/test/` cases
  with 0 difftest regressions, and improves the 7-workload single-threaded
  compute geomean to `0.81x`.

## Milestone 6: Native `_decimal`, interactive REPL, crash fixes, and >1,000 difftest burn-down

- **Hypothesis:** moving native stdlib modules under `src/modules/`,
  implementing pure safe-Blood `_decimal`, a native interactive REPL,
  `_queue`, and `resource`, fixing all four `Fatal Python error` runtime
  crashes, and burning down high-leverage object-model, tracing, I/O,
  compiler, and CLI parity gaps will push differential conformance past
  1,000 / 1,404 with zero regressions while preserving >2x startup speedup
  and 100% cold-import coverage.
- **Method:** land sequential, bisectable commits on `updates` verified
  with `blood test`, `tools/gen.py --check`, `tools/check_str_cases.py`,
  strict C11 linting (`-std=c11 -Wall -Wextra -Wpedantic -Werror`),
  `tools/difftest.py --progress`, `tools/run_cpython_tests.py`, a
  132-module stdlib cold-import probe, and release A/B benchmarks (median
  of 5 runs, no `nice`) against `/usr/bin/python3.12`.
- **Conformance progression (0 regressions throughout):**
  - Milestone 5 baseline (`a617fc6`): 452 unit, 902 / 1,403 difftest
  - `+ src/modules/ layout & mod_util cleanup` (`dac1efa`): 452 unit,
    902 / 1,403 difftest
  - `+ native safe-Blood _decimal` (`5f38813`): 452 unit, 907 / 1,403
    difftest (+5; `test_decimal_native` byte-for-byte parity)
  - `+ native interactive REPL` (`95e564c`): 452 unit, 908 / 1,404
    difftest (+`test_repl`, real PTY verified)
  - `+ fix all 4 Fatal Python error crashes` (`a1d04a7`, `9c949a9`):
    452 unit, 911 / 1,404 difftest (15/15 `test_thread_races`, 5/5
    `test_metaclass_lifetime` & `test_thread_ic`)
  - `+ Batch A builtins/descriptors/types/sys/gc` (`e80d69b`): 452 unit,
    931 / 1,404 difftest (+20)
  - `+ Batch B _queue, resource, POSIX/signal, pickle/module` (`b06c0db`):
    452 unit, 943 / 1,404 difftest (+12; 10/10 `test_poll_eintr`/
    `test_signal_siginterrupt`)
  - `+ Batch C object-model/descriptor/I/O/container/builtin parity`
    (`c08d6c3`): 452 unit, 978 / 1,404 difftest (+35)
  - `+ Batch D tracing/compiler/CLI/unraisablehook parity` (`fee1900`):
    452 unit, **1,005 / 1,404** difftest (**71.6%**, +103 over
    Milestone 5, 0 regressions)
- **Stdlib cold-import probe:** **132 / 132** (100%) modules cold-import
  cleanly (expanded with `decimal`, `queue`, `resource`, `code`, `cmd`,
  `codeop`, `fractions`, `numbers`, `calendar`, `colorsys`, `fileinput`,
  `getopt`, `getpass`, `gettext`, `graphlib`, `mimetypes`, `pkgutil`,
  `platform`, `quopri`, `reprlib`, `runpy`, `sched`, `timeit`).
- **CPython 3.12 `Lib/test/` harness (`python3.12 tools/run_cpython_tests.py`):**
  **1,089** passing cases across 18 unmodified suites, including **54 / 54**
  (100%, 0 fail, 0 err, 0 skip) on `test.test_queue`.
- **Release A/B performance vs CPython 3.12 (`>1.0x` = bpython faster):**
  - `startup_py`: 3.81 ms vs 8.69 ms (`2.28x`)
  - `startup_pyc`: 4.43 ms vs 9.43 ms (`2.13x`)
  - `compile_100fn`: 4.17 ms vs 9.59 ms (`2.30x`)
  - `mt_4threads` (300k iters/thread): 24.54 ms vs 27.47 ms (`1.12x`)
  - `dict_list`: 9.31 ms vs 14.54 ms (`1.56x`)
  - `str_fmt`: 10.03 ms vs 12.65 ms (`1.26x`)
  - `gen_itertools`: 15.53 ms vs 13.25 ms (`0.85x`)
  - `int_loop`: 54.76 ms vs 36.73 ms (`0.67x`)
  - `oop_dispatch`: 27.39 ms vs 13.11 ms (`0.48x`)
  - `float_math`: 30.62 ms vs 18.22 ms (`0.60x`)
  - `fib_rec`: 30.90 ms vs 14.28 ms (`0.46x`)
  - Geometric mean (7 single-threaded compute workloads): **0.76x**.
- **Conclusion:** Milestone 6 surpasses the 1,000 differential test mark
  (**1,005 / 1,404**, 71.6%, +103 net, 0 regressions), adds native
  `_decimal`, `_queue`, `resource`, and interactive REPL support, fixes
  all four `Fatal Python error` crashes, reaches 132/132 cold stdlib
  imports and 1,089 passing unmodified CPython `Lib/test/` cases, and
  improves `startup_py` (`2.28x`), `dict_list` (`1.56x`, aided by
  untracked empty/atomic dicts), `str_fmt` (`1.26x`), and `mt_4threads`
  (`1.12x`).

## Toolchain pin, lint gate, defect fixes, and cleanup pass

- **Hypothesis:** pinning Blood `0.0.20` in `package.blood` (skipping
  `v0.0.21`/`v0.0.22` due to the upstream `TriOuterTrim` miscompile),
  gating `blood lint` at 0 warnings by making `tools/gen.py` emit `?` only
  for fallible natives, enabling trapping `incref`/`decref` (D8), wiring
  bpython's compiler across all stdlib `.py` files in CI (D4), and
  committing a reproducible benchmark runner (`tools/bench.py`) hardens
  correctness and CI signal with no performance regression.
- **Findings and verification:**
  - **D1 (`test_threading_runs` hang):** already resolved on `main`
    (`be68a5d`) by Milestone 6's `SimpleQueue.get()` detach/attach and
    `TP_SUBCLASSES`/buffered-I/O locking fixes (`10 / 10` solo passes).
  - **D2 (`sys.set_int_max_str_digits`):** already fixed in `f70c78b`.
  - **D4 (stdlib compiler coverage):** `tools/check_stdlib_compile.py`
    compiles **755 / 755** non-test stdlib `.py` files with 0 errors under
    bpython's own source compiler; 6/6 representative no-pycache difftests
    pass.
  - **D5, D6, D8, D9:** removing `@overflow(wrap)` from `incref`/`decref`
    immediately caught a real refcount underflow in `seqt_key_grow`
    (`src/pyo/testsupport.blood`), which returned a borrowed `Val` without
    `newref`. Full difftest suite passes (**1,007 / 1,405**, 0 traps).
  - **Lint and dead-code cleanup:** `blood lint` warnings dropped from
    **70 -> 0** (0 warning suppressions; gated in CI), total advice
    dropped **970 -> 147** (`unused_fails` **861 -> 31** after stripping
    redundant `fails { PyErr }` from 830 annotated natives), 41 phantom
    startup names removed (`1,584 -> 1,543`), 34 dead `layout.blood`
    constants removed, and 28 files simplified via `err_swallow`,
    `defer obj_unlock`, and `errdefer` (net `-106` lines).
  - **Reproducible baseline (`python3.12 tools/bench.py --rounds 5`,
    Linux x86-64, 24 CPUs, Blood 0.0.20, Python 3.12.3, commit `5e41c15`):**
    `startup_py` 3.70 ms (`2.66x`), `startup_pyc` 3.82 ms (`2.31x`),
    `compile_100fn` 4.48 ms (`2.10x`), `mt_4threads` 29.22 ms (`1.13x`),
    `dict_list` 11.18 ms (`1.33x`), `str_fmt` 12.84 ms (`1.03x`),
    `gen_itertools` 16.29 ms (`0.84x`), `int_loop` 50.92 ms (`0.74x`),
    `oop_dispatch` 31.86 ms (`0.42x`), `float_math` 27.72 ms (`0.67x`),
    `fib_rec` 31.80 ms (`0.50x`), 7-workload compute geomean **`0.74x`**.

## Milestone 7: streaming `zlib`, OpenSSL `_hashlib`, VM perf, and conformance

- **Hypothesis:** replacing non-streaming `zlib` and pure-Blood standard
  digests with isolated C11 shims (`libz` and OpenSSL 3 `libcrypto`),
  profiling release hot paths with `blood profile`, landing data-backed VM
  optimizations (dense native IDs, `FOR_ITER` fast paths, per-thread
  `frame_pool` + zero-copy move-args calls, and versioned inline caches),
  and burning down high-leverage differential failures will clear
  `test_zlib` and `test_hashlib` at 100% OK, push single-threaded compute
  past CPython 3.12 (`>1.0x`), and surpass 1,060 / 1,404 differential tests
  with zero regressions.
- **Library upgrades:**
  - `src/ffi/zlib_shim.c` (`ZlibHost`): streaming `compressobj`,
    `decompressobj`, `_ZlibDecompressor`, `Z_SYNC_FLUSH`/`Z_FULL_FLUSH`/
    `Z_BLOCK`, `zdict`, `wbits`, `copy()`, and `max_length`. Unmodified
    `test.test_zlib` passes **72 / 72** (4 skipped, 0 fail, 0 err).
  - `src/ffi/hashlib_shim.c` (`HashlibHost`): OpenSSL 3 `EVP_MD_CTX`,
    `EVP_MAC` HMAC, `PKCS5_PBKDF2_HMAC`, `EVP_PBE_scrypt`, and
    `CRYPTO_memcmp` for standard digests while keeping pure-Blood RFC 7693
    BLAKE2b/BLAKE2s (including tree hashing parameters). Unmodified
    `test.test_hashlib` passes **67 / 67** (11 skipped, 0 fail, 0 err,
    including 4 GiB streaming tests).
- **Release profiling (`blood profile bpython.main --release --sample
  --lines` at `e50153e`):**
  - `oop_dispatch` (1.5M calls, 227.38 ms, 9.135B insns, IPC 7.31):
    `dict_find_str` 15.1% self (24.5% incl), `ld` 12.2%, `run` 6.9%
    (93.1% incl), `decref` 4.5% (11.0% incl), `op_store_attr` 4.1%
    (16.7% incl), `mem_fill` 3.7%.
  - `fib_rec` (`fib(31)`, 297.42 ms, 11.825B insns, IPC 7.15): `run` 29.2%
    (96.2% incl), `ld` 8.2%, `mem_fill` 6.6% (7.9% incl via `alloc_words`),
    `st` 5.3%, `dict_find_str` 3.8% (6.9% incl), `take_block` 1.9%.
  - `int_loop` (10M iters, 398.54 ms, 18.974B insns, IPC 8.59):
    `dict_find_str` 21.4% (37.2% incl), `run` 14.7% (95.7% incl), `ld`
    13.9%, `op_store_name` 5.6% (44.2% incl), `dk_entry` 5.6%.
  - `float_math` (1.5M calls, 210.31 ms, 8.372B insns, IPC 7.23):
    `dict_find_str` 11.0% (20.3% incl), `ld` 11.0%, `run` 6.6%
    (95.6% incl), `op_load_name` 4.4% (25.6% incl), `math_sqrt` 4.4%.
- **Staged A/B performance progression (`python3.12 tools/bench.py
  --rounds 5`, median of 5 runs, no `nice`):**
  - Baseline (`e50153e`): `int_loop` 50.15 ms (`0.73x`), `oop_dispatch`
    28.65 ms (`0.50x`), `float_math` 27.48 ms (`0.68x`), `fib_rec`
    33.50 ms (`0.44x`), geomean **`0.75x`**.
  - `+ dense native IDs, dict_find_str hoist, FOR_ITER/STORE_NAME fast
    paths` (`16c4e0e`): `int_loop` 38.06 ms (`1.04x`), `dict_list`
    9.64 ms (`1.53x`), geomean **`0.82x`**.
  - `+ per-thread frame_pool and move-args frame_alloc_fast` (`34c59b1`):
    `fib_rec` 23.45 ms (`0.63x`), `oop_dispatch` 22.87 ms (`0.59x`),
    geomean **`0.88x`**.
  - `+ versioned LOAD_GLOBAL/LOAD_ATTR/STORE_ATTR ICs` (`ec1a716`):
    `oop_dispatch` 14.95 ms (`0.97x`), `fib_rec` 20.69 ms (`0.71x`),
    geomean **`0.97x`**.
  - `+ lazy per-Code CODE_NAME_CACHE` (`fec6995`): `int_loop` 24.02 ms
    (`1.54x`), `float_math` 19.78 ms (`0.97x`), geomean **`1.06x`**.
  - Final commit after conformance + 34 fresh-eyes review fixes
    (`09c44e2`): `startup_py` 3.82 ms (`2.55x`), `startup_pyc` 3.97 ms
    (`2.48x`), `compile_100fn` 3.99 ms (`2.54x`), `mt_4threads` 27.52 ms
    (`1.17x`), `dict_list` 9.72 ms (`1.56x`), `str_fmt` 11.19 ms
    (`1.11x`), `gen_itertools` 14.90 ms (`0.92x`), `int_loop` 23.70 ms
    (`1.57x`), `oop_dispatch` 14.16 ms (`1.11x`), `float_math` 22.22 ms
    (`0.86x`), `fib_rec` 20.19 ms (`0.73x`), **7-workload compute geomean
    `1.08x`** (+46% over `main`).
- **Conformance progression (0 regressions throughout):**
  - Baseline (`49cdd00`): **1,007 / 1,405** difftest, **1,089** CPython
    `Lib/test/` cases (18 suites).
  - Final (`09c44e2`): **1,066 / 1,404** difftest (**75.9%**, +59 net),
    **1,331** passing cases across **19** unmodified CPython `Lib/test/`
    suites (9 suites 100% OK, including `test_zlib`, `test_hashlib`, and
    `test_queue`; `test_json` recursion SIGSEGV eliminated via
    `EVAL_NATIVE_MAX = 400`).
- **Conclusion:** profiling pinpointed dict probing (`dict_find_str`),
  frame allocation/zeroing (`mem_fill`), and attribute lookup as the
  dominant bottlenecks; addressing those four targets directly lifted the
  single-threaded compute geomean from `0.74x` to **`1.08x` vs CPython
  3.12** while raising differential conformance to **1,066 / 1,404** with
  zero regressions and zero lint warnings.

## Milestone 8: conformance burn-down, POSIX/stdlib modules, and FIFO locks

- **Hypothesis:** burning down differential failures across the compiler,
  object model, GC, codecs, I/O, datetime, math/cmath, and native POSIX
  modules (`pwd`, `grp`, `termios`, `syslog`, `_symtable`, PEP 578
  `sys.audit`, POSIX `signal`/`time`/`posix` helpers) will surpass 1,200 /
  1,403 differential tests (>85%) and expand unmodified CPython `Lib/test/`
  coverage past 4,500 passing cases while preserving zero lint warnings and
  100% `blood test` pass rate.
- **Conformance progression (0 regressions throughout):**
  - Baseline (`ccc90f6`): **1,066 / 1,404** difftest (75.9%), **1,331**
    CPython `Lib/test/` cases across 19 suites (9 suites 100% OK).
  - Phase 1–2 (`0d45328`..`7dfbeed`): MT `__dict__`/`lru_cache`/socket
    fixes, PEP 578 `sys.audit`, `signal` waits/`pthread_kill`, native
    `pwd`/`grp`/`termios`/`syslog`/`_symtable`, safe POSIX helpers.
  - Phase 3 (`e6f12b7`..`0ab75fd`): drove `test_enum`, `test_re`,
    `test_binascii`, `test_heapq`, `test_dataclasses`, `test_collections`,
    `test_csv`, and `test_pyexpat` to 100% OK; eliminated `test_json`
    crasher and thread-registry STW deadlock; expanded
    `tools/run_cpython_tests.py` from 19 to **46** suites.
  - Phase 4 (`a8582a7`..`27999c2`): 15 conformance batches spanning PEP 646
    star annotations, PEP 626 frames/`f_lineno` jumps, PEP 495 datetime
    `fold`/local zones, `site` startup import, `ResourceWarning`
    finalizers, single-threaded small-tuple free list (sizes `1..=20`) and
    GC scheduling parity, AST validation, `libm` special-function shims for
    `math`/`cmath`/`float`/`complex`, and `posix_ext_shim.c` (`*at` stat,
    `utimensat`, `chown`, `statvfs`, `tzset`, POSIX clocks, `sched_param`,
    abstract `AF_UNIX`) -> **1,202 / 1,403** difftest (**85.7%**, +136 net,
    0 regressions).
  - Phase 5 (`3487853`..`25a1346`): fixed 30 verified findings from a
    3-angle fresh-eyes code review of `main..updates` (FFI/POSIX/signal,
    core runtime/GC/VM, compiler/stdlib), plus replaced the LIFO waiter
    stack in `_thread` word locks (`word_lock_acquire`/`word_lock_release`)
    with an `O(1)` circular doubly-linked FIFO queue, eliminating 18–90s+
    starvation timeouts on `test_queue.PySimpleQueueTest` (now 5/5 runs at
    7.6–9.0s, 54/54 OK).
  - Final unmodified CPython `Lib/test/` (`tools/run_cpython_tests.py`):
    **4,640** passing cases across **46** suites (**38 / 46** suites 100%
    OK, 0 crashes, 0 timeouts).
- **Performance measurements (`python3.12 tools/bench.py --rounds 5`,
  Linux x86-64, 24 CPUs, Blood 0.0.20, Python 3.12.3, commit `25a1346`,
  median of 5 runs, no `nice`):**
  - Enabling CPython-compliant `import site` at startup adds ~3.4 ms to
    default subprocess startup (loading 24 modules vs 12 previously;
    bpython is still faster than CPython both with `site` at 6.93 ms vs
    9.71 ms `1.40x` and with `-S` at 3.88 ms vs 5.16 ms `1.33x`). Because
    Milestone 7 skipped `import site`, its `1.08x` end-to-end geomean
    included a ~4 ms startup advantage on short 10–25 ms scripts.
  - End-to-end with `import site` on both interpreters: `startup_py`
    6.93 ms (`1.40x`), `startup_pyc` 7.57 ms (`1.16x`), `compile_100fn`
    7.32 ms (`1.31x`), `mt_4threads` 20.19 ms (`1.53x`), `dict_list`
    12.38 ms (`1.10x`), `str_fmt` 13.77 ms (`0.91x`), `gen_itertools`
    18.23 ms (`0.76x`), `int_loop` 26.24 ms (`1.38x`), `oop_dispatch`
    16.09 ms (`0.82x`), `float_math` 22.90 ms (`0.78x`), `fib_rec`
    23.49 ms (`0.63x`), **7-workload compute geomean `0.88x`**.
  - Pure-compute comparison (`-S`, matching Milestone 7's no-`site`
    startup): `int_loop` 23.42 ms (vs 23.70 ms), `oop_dispatch` 13.29 ms
    (vs 14.16 ms), `float_math` 19.96 ms (vs 22.22 ms), `dict_list`
    9.84 ms (vs 9.72 ms) — compute loops remained flat or improved while
    `mt_4threads` sped up from `1.17x` to **`1.53x`**.
- **Conclusion:** Milestone 8 raises differential conformance by +136 net
  tests to **1,202 / 1,403 (85.7%, 0 regressions)** and expands unmodified
  CPython `Lib/test/` passes from 1,331 (9/19 OK) to **4,640 (38/46 OK)**
  with zero lint warnings, zero crashes, and FIFO-fair `_thread` locks.

## Milestone 9: high-ROI conformance burn-down and `@cold` perf recovery

- **Hypothesis:** targeting the highest-ROI conformance items — native
  modules (`_locale`, `_collections.OrderedDict`, `_multibytecodec` +
  `_codecs_{cn,hk,iso2022,jp,kr,tw}`, `faulthandler`, `_asyncio`, PEP 669
  `sys.monitoring`, `_lsprof`, `_tracemalloc`), POSIX `*at`/Linux
  extensions, `PyCF_TYPE_COMMENTS`, and compiler/runtime parity — will
  surpass 1,280 / 1,403 difftests (>91%) and 10,000 passing unmodified
  CPython `Lib/test/` cases, and outlining cold hooks with `@cold` plus
  targeted VM fast paths will recover single-threaded compute geomean to
  `>= 1.00x` vs CPython 3.12.
- **Conformance progression (0 regressions throughout):**
  - Baseline (`bc8c9df`): **1,202 / 1,403** difftest (85.7%), **4,640**
    CPython `Lib/test/` cases across 46 suites (38 / 46 OK).
  - Phase 1–3 (`8298c62`..`96c52f2`): expanded `tools/run_cpython_tests.py`
    from 46 to **147** unmodified CPython `Lib/test/` suites; drove
    `test_xml_etree`, `test_struct`, `test_gc`, `test_pathlib`,
    `test_raise`, `test_argparse`, `test_pstats`, `test_ast`, and 90+
    other suites to 100% OK; implemented native `_locale`, `OrderedDict`,
    CJK multibyte codecs (`tools/gen_cjk.py` + `src/ffi/cjk_codecs_shim.c`),
    `faulthandler`, `_asyncio`, `sys.monitoring`, `_lsprof`,
    `_tracemalloc`, `PyCF_TYPE_COMMENTS`, `resource.prlimit`, `_socket.dup`,
    and POSIX `*at`/`dir_fd`/fd `scandir`/`eventfd`/`sendfile`/`openpty`/
    `execv*` -> **1,281 / 1,403** difftest (**91.3%**, +79 net, 0
    regressions).
  - Phase 5 (`701d0c5`..`ea04e95`): fixed all fair findings from a 3-angle
    fresh-eyes code review of `main..updates` (core/VM/perf/runtime,
    compiler/CLI/tools/CI, FFI/POSIX/CJK/modules), including MT
    `object_set_class` and `OrderedDict` shared-iterator races, GB18030
    2-byte delta tables, and exception-table stack depth ordering in
    `compile_try_except` / `compile_try_star_except` (eliminating crashes
    in `test_raise` and `test_argparse`).
  - Final unmodified CPython `Lib/test/` (`tools/run_cpython_tests.py` at
    `ea04e95`): **11,947** passing cases across **147** suites (**136 /
    147** 100% OK, 510 skipped, 47 fail, 101 err, 0 crashes, 0 timeouts).
- **Profile-guided performance recovery (`python3.12 tools/bench.py
  --rounds 5`, Linux x86-64, 24 CPUs, Blood 0.0.20, Python 3.12.3, median
  of 5 runs, no `nice`):**
  - Adding `sys.monitoring`, `sys.settrace`, and `_tracemalloc` hooks
    inline in the VM and allocator initially regressed the 7-workload
    compute geomean from `0.88x` to `0.77x`.
  - Commit 4A (`13b5a70`, `@cold` outlining of monitoring/tracing/
    tracemalloc hooks, removing `try/catch` and `defer` from `run()`,
    `@inline` `eval_breaker` / `@cold` `pending_work`): `0.77x` -> **`0.85x`**.
  - Commit 4B (`f1542cd`, `@cold` `obj_dealloc`/`drain_trash`, `T_BUILTIN`
    `MK_ONE`/`MK_NOARGS` fast paths, inlined immediate-int arithmetic and
    comparisons, zero-temp `str_from_i64_dec`, `bi_sum`/`islice` fast
    paths): `0.85x` -> **`0.96x`**.
  - Commit 4C (`19fe242`, `frame_enter_fast`, `@cold` slow paths,
    `eval_frame_gen` + `gen_iternext_raw`, fused immediate-int compare-jump,
    `hash_imm` dict fast path): `0.96x` -> **`0.98x`**. An intermediate
    variant that inlined `OP_CALL`/`OP_LOAD_GLOBAL`/`OP_FOR_ITER` into
    `run()` bloated the dispatch loop and hurt `str_fmt`/`dict_list`/
    `int_loop`, and eliding per-opcode `F_LASTI` updates broke 5
    frame-lineno/warning tests; reverting both kept `run()` compact with
    exact `F_LASTI` and 0 regressions.
  - Commit 4D (`5267a98`, `math_sqrt`/`sin`/`cos` immediate fast paths,
    inlined `float_binop_fast`, `@cold` attr cache misses, single-frame
    `eval_sum_gen_ints` generator sum loop): `0.98x` -> **`1.04x`**.
  - Final idle-CPU run after review fixes (`ea04e95`): `startup_py`
    8.57 ms (`1.15x`), `startup_pyc` 10.01 ms (`1.12x`), `compile_100fn`
    11.25 ms (`1.15x`), `mt_4threads` 21.91 ms (`1.66x`), `dict_list`
    16.14 ms (`0.98x`), `str_fmt` 14.11 ms (`1.08x`), `gen_itertools`
    15.42 ms (`1.05x`), `int_loop` 33.16 ms (`1.41x`), `oop_dispatch`
    20.91 ms (`0.92x`), `float_math` 20.97 ms (`1.10x`), `fib_rec`
    28.05 ms (`0.61x`), **7-workload compute geomean `1.00x`**.
- **Conclusion:** Milestone 9 lifts differential conformance to **1,281 /
  1,403 (91.3%, +79 net, 0 regressions)** and unmodified CPython
  `Lib/test/` coverage to **11,947 passing cases across 147 suites
  (136 / 147 OK, 0 crashes/timeouts)** while recovering single-threaded
  compute performance from `0.77x` to **`1.00x` geomean** (`1.66x` on
  `mt_4threads`) via `@cold` hook outlining and compact VM fast paths.

## Milestone 10: fork/subprocess/OS parity, full stdlib native modules, and dlopen tier

- **Hypothesis:** closing the remaining non-C-API stdlib gaps — STW-safe
  multithreaded `os.fork()`/`forkpty()`, async-signal-safe C11
  `_posixsubprocess.fork_exec()`, Linux POSIX syscalls (`posix_spawn*`,
  `*xattr`, `copy_file_range`/`splice`, `pipe2`, `closerange`, `sysconf`),
  `_socket` `sendmsg`/`recvmsg`/`SCM_RIGHTS`/in-place `connect(2)`/
  `getpeername(2)`, OS-backed `mmap(2)`, direct-linked `_opcode`/
  `_statistics`/`_posixshmem`/`_multiprocessing`/`_zoneinfo`/
  `_elementtree`/`_curses`/`_curses_panel`, runtime-`dlopen` `_gdbm`/
  `_dbm`/`readline` (zero link-time GPL dependency), and driving the
  remaining non-OK curated suites (`test_fcntl`, `test_json`,
  `test_contextlib`, `test_module`, `test_positional_only_arg`,
  `test_functools`, `test_typing`, `test_patma`, `test_mmap`,
  `test_sqlite3.{test_backup,test_factory,test_types}`, `_ssl`) — will
  push differential conformance above 93% and unmodified CPython
  `Lib/test/` coverage above 17,000 passing cases with 0 regressions and
  no compute-geomean regression.
- **Conformance progression (0 regressions throughout):**
  - Baseline (`a6f2a21`): **1,281 / 1,403** difftest (91.3%), **11,947**
    CPython `Lib/test/` cases across 147 suites (136 / 147 OK).
  - Bucket 1 (`9369333`..`6024eb2`): STW-safe MT `os.fork()`/`forkpty()`
    with child `PoolTasks` continuation and pooled worker threads; Linux
    POSIX syscalls (`posix_extra_mod.blood`); async-signal-safe C11
    `_posixsubprocess.fork_exec()` + `preexec_fn`; `_socket.sendmsg`/
    `recvmsg`/`recvmsg_into` (`SCM_RIGHTS`).
  - Bucket 2 (`8064c57`..`9d4bbad`): direct-linked `_opcode`,
    `_statistics`, `_posixshmem`, `_multiprocessing` (`SemLock`),
    `_zoneinfo` (TZif v1/v2/v3), `_elementtree` (over `pyexpat`), and
    `_curses`/`_curses_panel` (MIT `libncursesw`/`libpanelw`).
  - Bucket 3 (`7c0efbd`..`146da21`): drove 9 of 11 previously non-OK
    curated suites to 100% OK (`test_fcntl`, `test_json`,
    `test_contextlib`, `test_module`, `test_positional_only_arg`,
    `test_functools`, `test_typing`, `test_patma`, `test_mmap` over real
    OS `mmap(2)`/`mremap(2)`), cut `test_ssl` errors from 78 -> 7 (0
    hangs), drove `test_sqlite3.{test_backup,test_factory,test_types}` to
    87/87 OK, fixed in-place POSIX `connect(2)` (driving `test_httplib`
    135/135 and `test_ftplib` 93/93 to 100% OK), and expanded
    `tools/run_cpython_tests.py` to 170 suites.
  - Runtime `dlopen` tier (`b97baea`..`b75a3f9`): added `_gdbm`
    (`libgdbm.so.6`), `_dbm` (`libgdbm_compat.so.4`), and `readline`
    (`libreadline.so.8`/`libedit.so.2` + `input()` PTY hook) via
    `dlopen(..., RTLD_LAZY | RTLD_LOCAL)` with zero build-time or
    link-time GPL dependencies. Unlocked `test_gdbm`, `test_dbm`,
    `test_readline_native` difftests and `test_dbm`, `test_dbm_dumb`,
    `test_dbm_gnu`, `test_dbm_ndbm`, `test_readline` (5/5 suites 100% OK),
    and lifted `test_shelve` from 182 -> 350/350 OK.
  - 3-angle fresh-eyes code review fixes (`ab7c51b`..`4351289`): fixed
    every fair finding across core/fork/threading/memoryview (`G_FORK_GEN`
    waiter invalidation, `G_SPAWNED_WORKERS` pool cap, generator/inner
    `eval_fork_child_pool` re-entry), FFI/POSIX/subprocess/socket/mmap/
    SSL/curses (`bp_close_all_except` bound, `bp_confstr`/`bp_getgrouplist`
    negative-return ABI, `MSG_CTRUNC` clamp, real `setsockopt(2)`,
    `mmap.resize(0)` safety, `curses` GC cycle and signed-char fixes),
    and new modules (GC subclass double-counting across 5 types,
    `Element` slice/`__setstate__`/mutation/recursion safety, TZif UTF-8
    validation and saturating timestamps, `SemLock._rebuild` ownership
    and `NaN` timeout handling).
  - Final conformance at `4351289`: **1,311 / 1,403** difftest
    (**93.4%**, +30 net, 0 regressions), **17,341** passing cases across
    **175** unmodified CPython `Lib/test/` suites (**171 / 175** 100% OK,
    565 skipped, 44 fail, 14 err, 0 crashes, 0 timeouts).
- **Performance guard (`python3.12 tools/bench.py --rounds 7`, Linux
  x86-64, 24 CPUs, Blood 0.0.20, Python 3.12.3, commit `4351289`, median
  of 7 runs, no `nice`):**
  - `startup_py` 8.51 ms (`1.00x`), `startup_pyc` 8.76 ms (`1.07x`),
    `compile_100fn` 11.53 ms (`0.86x`), `mt_4threads` 21.28 ms (`1.49x`),
    `dict_list` 11.74 ms (`1.12x`), `str_fmt` 11.75 ms (`1.06x`),
    `gen_itertools` 15.56 ms (`1.09x`), `int_loop` 31.00 ms (`1.28x`),
    `oop_dispatch` 19.37 ms (`0.80x`), `float_math` 19.17 ms (`1.11x`),
    `fib_rec` 24.13 ms (`0.64x`), **7-workload compute geomean `0.99x`**
    (`1.00x` at `146da21`).
- **Conclusion:** Milestone 10 lifts differential conformance to **1,311 /
  1,403 (93.4%, +30 net, 0 regressions)** and unmodified CPython
  `Lib/test/` coverage to **17,341 passing cases across 175 suites
  (171 / 175 OK, 0 crashes/timeouts)** while keeping the MIT binary
  free of link-time GPL dependencies via runtime `dlopen` and preserving
  `~1.00x` single-threaded compute parity (`1.49x` on `mt_4threads`).

## Milestone 11: Blood v0.0.25 + dedicated `std.sys.Thread` runtime & 100% thread/fork/signal/mp conformance (2026-12-27)

- **Hypothesis:** upgrading to Blood `0.0.25` (locally self-host
  bootstrapped from source) and replacing `std.tasks.PoolTasks` and
  `eval_fork_child_pool` with dedicated 1:1 `std.sys.Thread` OS threads,
  `Shared<World>` entered once per OS thread (zero `Shared.with` on hot
  `ld`/`st`), a lazy reaper thread, and a zero-fd futex-driven signal-pump
  thread eliminates the carrier limit, nested-callback fork hangs, and
  signal/lock-interruption conformance gaps while preserving or improving
  compute throughput.
- **What we observed:**
  - Initial `Shared.with(w.inner, ...)` inside `ld()`/`st()` regressed
    `int_loop` 5× (`155.10 ms`, 0.27× geomean) because `Shared.with` is a
    non-inlined cross-module call. Hoisting `Shared.with(owner.inner, ...)`
    to a single outer call per OS thread (`main` and `py_thread_entry`)
    and carrying `WorldOwner` on linear `Thread` restored single-instruction
    `ld`/`st` and sped `int_loop` up **5.7×** to **27.21 ms (1.44× vs
    CPython)**.
  - Replacing `eventfd` in `bp_signal_wait_event` with zero-fd Linux
    `FUTEX_WAIT_PRIVATE`/`FUTEX_WAKE_PRIVATE` kept fd 3 free (fixing
    `test_fileio` and `test_select_epoll`) and immune to `os.closerange()`.
  - Blocking all catchable signals on internal helper threads (`bp-signal`,
    `bp-reaper`), routing `os.kill`/`signal.raise_signal` through real OS
    `kill(2)`/`raise(3)`, adding `_signal.pause()`, `sys.thread_info`,
    cross-thread `_settraceallthreads`/`_setprofileallthreads`, PEP 475
    signal-interruptible main-thread `Lock`/`RLock` (`MAIN_LOCK_SEM`),
    STW detach on blocking `open`/`openat`/`sendfile`, atomic locked
    `dict`/`list` snapshots (`dict_view_snapshot`, `list_to_tuple`), and
    `faulthandler._sigsegv` brought **100%** of thread, fork, signal,
    `concurrent.futures`, and `multiprocessing` (`fork`, `forkserver`,
    `spawn`, `main_handling`) suites to pass.
  - Conformance: **1,316 / 1,406** difftest (**93.6%**, 0 regressions),
    **18,706** passing cases across **197** unmodified CPython `Lib/test/`
    suites (**193 / 197** 100% OK, 786 skipped, 30 fail, 13 err, 0
    crashes/timeouts), plus `test_threading` 206/206 non-`_testcapi` OK.
- **Performance (`python3.12 tools/bench.py --rounds 7`, Linux x86-64,
  24 CPUs, Blood 0.0.25, Python 3.12.3, median of 7 runs):**
  - `startup_py` 8.76 ms (`1.09x`), `startup_pyc` 9.02 ms (`1.40x`),
    `compile_100fn` 8.68 ms (`1.23x`), `mt_4threads` 21.24 ms (`1.47x`),
    `dict_list` 14.94 ms (`0.96x`), `str_fmt` 14.21 ms (`0.93x`),
    `gen_itertools` 13.36 ms (`1.29x`), `int_loop` 27.21 ms (`1.44x`),
    `oop_dispatch` 18.07 ms (`0.85x`), `float_math` 17.85 ms (`1.15x`),
    `fib_rec` 24.06 ms (`0.65x`), **7-workload single-threaded compute
    geomean `1.01x`**.
- **Conclusion:** Dedicated `std.sys.Thread` + single-entry `Shared<World>`
  + zero-fd futex `signal_pump` delivers 100% thread/fork/signal/futures/mp
  conformance and pushes bpython past CPython 3.12 on single-threaded
  compute geomean (**1.01×**) while keeping `mt_4threads` at **1.47×**.

## Milestone 12: Conformance burn-down wave (`197 → 313` CPython `Lib/test/` suites) (2026-12-27)

- **Hypothesis:** eliminating all remaining `blood trap` crashes across the
  full CPython 3.12 `Lib/test/` corpus, curating verified 100%-OK non-stub
  suites, backing `select`/`poll`/`epoll` with native POSIX `poll(2)` and
  Linux `epoll(7)`, and closing high-ROI compiler, tracing/profiling,
  warnings, codecs, and CLI/locale gaps can lift curated CPython 3.12
  conformance above 305 suites without regressing performance.
- **What we did (phased across Tier 0, Tier 1, Tier 2A, and Tier 2B):**
  - **Tier 0 (all 4 corpus `blood trap` crashes eliminated):** fixed
    `warnings_mod` NULL-frame/filter guards, `type.__new__` / `gc`
    tracking, `posix` / `_posixsubprocess` fd-closing edge cases, and
    inlined comprehension `SC_CLASS` symtable/closure layout; added
    `TIO_FLUSH_LOCK` in `TextIOWrapper` and `word_lock_acquire` backoff
    fixes.
  - **Tier 1 curation:** audited and added 75 already-100%-OK unmodified
    non-stub CPython `Lib/test/` suites (`197 → 272`).
  - **Tier 2A (24 high-ROI 1–2 fail suites cleared):** cleared
    `test_zoneinfo`, `test_xml_etree_c`, `test_codecs`,
    `test_codeccallbacks`, `test_codecencodings_tw`, `test_generators`,
    `test_genexps`, `test_pep646_syntax`, `test_site`, `test_super`,
    `test_tty`, `test_termios`, `test_memoryview`/PEP 688 buffer protocol
    gaps, and 12 additional suites (`272 → 294`).
  - **Tier 2B — Native `poll(2)` / Linux `epoll(7)`:** implemented
    `bp_poll_fds`, `bp_epoll_create1`, `bp_epoll_ctl`, `bp_epoll_wait` in
    `src/ffi/posix_ext_shim.c` and wired `select.select`/`poll`/`epoll`
    (including `epoll.fromfd` and concurrent-poll guard), clearing
    `test_select`, `test_poll`, `test_epoll`, and `test_selectors` (78/78).
  - **Tier 2B — Compiler/async/future, tracing/profiling/warnings, CLI/UTF-8/locale:**
    cleared `test_eof`, `test_source_encoding`, `test_code_module`,
    `test_codeop`, `test_asyncgen`, `test_future_stmt`, `test_pulldom`,
    `test_profile`, `test_cprofile`, `test_trace`, `test_tracemalloc`,
    `test_warnings` (144/144), `test_cmd_line_script` (47/47),
    `test_utf8_mode`, `test_c_locale_coercion`, and `test_repl` (`294 → 313`).
  - **Fresh-eyes review:** resolved all 12 findings across `select_mod`,
    `posix_ext_shim.c`, `cjk_codecs_mod`, `io_text`, `typenew`,
    `symtable`/`compile`, `sysmod`, and `main`, plus the `termios`
    `ICANON`/`VMIN`/`VTIME` regression.
- **Conformance (`6124186`):**
  - `blood lint`: **0 warnings**; `blood test`: **451 / 451** passed.
  - `tools/difftest.py`: **1,320 / 1,408** passed (**93.8%**, 0 regressions).
  - `tools/run_cpython_tests.py`: **22,670** passing cases across **313**
    unmodified CPython `Lib/test/` suites (**311 / 313** 100% OK, 0
    crashes/timeouts; only `test_sqlite3` `_testcapi` and `test_ssl`
    Tier 3 remain non-OK).
- **Performance (`python3.12 tools/bench.py --rounds 7`, Linux x86-64,
  24 CPUs, Blood 0.0.25, Python 3.12.3, commit `6124186`, median of 7 runs):**
  - `startup_py` 7.99 ms (`1.31x`), `startup_pyc` 8.04 ms (`1.26x`),
    `compile_100fn` 9.02 ms (`1.25x`), `mt_4threads` 22.01 ms (`1.48x`),
    `dict_list` 15.01 ms (`1.06x`), `str_fmt` 14.30 ms (`1.03x`),
    `gen_itertools` 15.83 ms (`0.99x`), `int_loop` 29.79 ms (`1.42x`),
    `oop_dispatch` 17.42 ms (`0.83x`), `float_math` 17.88 ms (`1.17x`),
    `fib_rec` 23.50 ms (`0.72x`), **7-workload single-threaded compute
    geomean `1.01x`**.
- **Conclusion:** Conformance jumped by **+116 curated CPython 3.12 suites**
  (`197 → 313`, **311 / 313** 100% OK, **+3,964** passing cases) with
  zero performance regression (**1.01×** compute geomean, **1.48×**
  `mt_4threads`, **1.31×** `startup_py`).

## Milestone 13: Packaging (`venv`/`pip`), full `test_ssl`, CJK codecs, hang elimination, and conformance wave (`313 → 360` suites) (2026-12-27)

- **Hypothesis:** bringing packaging/3rd-party pure-Python wheel workflows
  (`venv`, `ensurepip`, `pip`, default `.pyc` generation) and opt-in
  `--network`/`--bigmem` tiers into scope, closing all 37 `test_ssl`
  failures/errors and all 6 remaining CJK codec suites, eliminating all 5
  confirmed corpus hangs, and clearing high-ROI stdlib/compiler/asyncio
  suites can lift curated CPython 3.12 conformance from 313 to 360 suites
  with 0 failures across the entire suite.
- **What we did (phased across 8 bisectable commits on `updates`):**
  - **Curation & opt-in tiers (`747d9de`):** added 27 verified 100%-OK
    suites (`313 → 340`, including `test_bigmem`/`test_largefile` low-RAM
    subsets and 20 `test_asyncio` submodules) and added `--network` and
    `--bigmem` local tiers to `tools/run_cpython_tests.py`.
  - **Packaging, `venv`, `pip`, `importlib`, `frozen` (`9d8e009`):**
    implemented `sys.dont_write_bytecode = False` default, `sys.orig_argv`,
    `sys.is_finalizing`, `sys.flags` CLI parity, `pyvenv.cfg` detection,
    `_imp` frozen module APIs, and `tests/test_venv_pip_wheel.py`
    (end-to-end offline `venv` + `ensurepip` + `pip install` wheel + `.pyc`
    + `importlib.metadata`), clearing `test_venv`, `test_support`,
    `test_frozen`, and `test_importlib` (`340 → 344`).
  - **Full `test_ssl` (`7b4c2d2`, 166/166 passed, 17 skipped, 0 fail/err):**
    added `_ssl.Certificate` (`T_SSL_CERT`), `TPF_IMMUTABLE` on all `_ssl`
    types, full X.509 SAN/AIA/CRLDP/even-hex serial decode, OpenSSL 3
    error mapping, lazy cert-chain password callbacks, `SSL_write_ex`,
    deprecation warnings, `get_ciphers()`, `shared_ciphers()` intersection,
    `session_stats()`, `SSL_SESSION_dup`, SNI alerts/unraisable hooks, TLS
    1.3 PHA, `keylog_filename`, and `_msg_callback`.
  - **All 7 CJK codec suites (`08597f7`, 410/410 passed, 4 skipped, 0 fail/err):**
    fixed GB18030/HZ error lengths, Big5-HKSCS combining pairs, Shift-JIS/
    CP932/EUC-JP, EUC-KR composed Hangul filler & Johab, ISO-2022 escapes/
    SS2, and `_multibytecodec` `AttributeError`/portable `getstate`/`setstate`
    (`344 → 350`).
  - **5 confirmed hangs + 6 stdlib suites (`57cf376`):** fixed `test_descr`
    `tp_base` cycle hang, `test_decimal` format width overflow hang,
    `test_io` buffered write signal check, `test_socket` `sendall` signal
    check, and `test_asyncio.test_tasks` `get_loop` check; cleared
    `test_math` (76/76), `test_array` (773/773), `test_isinstance` (23/23),
    `test_ordered_dict` (287/287), `test_print` (10/10), and `test_tarfile`
    (611/611) (`350 → 356`).
  - **Compiler + `test_asyncio` wave (`075d407`):** cleared `test_grammar`
    (79/79) and `test_asyncio.{test_events,test_unix_events,test_base_events}`
    (494/494) plus exported `os.statvfs_result`/`times_result` (`356 → 360`).
  - **3-way fresh-eyes self-review & free-threaded `set` snapshot fix
    (`91611ed`, `7cf938c`):** fixed all fair findings across core VM/CLI/
    compiler, `ssl_shim.c`/`cjk_codecs_shim.c`, and native modules; fixed
    `iso2022_jp_2` decoder reset G2 preservation (`test_cjk_codec_state.py`);
    extended `dict_view_snapshot()` to atomically lock and snapshot
    `set`/`frozenset` in `list()`/`tuple()` (permanently eliminating a
    concurrent `Set changed size during iteration` flake in
    `test_importlib.test_threaded_import`); and fixed `FAIL_RE` in
    `tools/run_cpython_tests.py` to ignore `expected failures=N`.
- **Conformance (`7cf938c`):**
  - `blood lint`: **0 warnings**; `blood test`: **451 / 451** passed.
  - `tools/difftest.py`: **1,323 / 1,409** passed (**93.9%**, 0 regressions).
  - `tools/run_cpython_tests.py`: **27,772** passing cases across **360**
    unmodified CPython `Lib/test/` suites (**359 / 360** 100% OK, **0**
    failures, 0 crashes/timeouts; only `test_sqlite3` has 6 `_testcapi`
    import errors).
  - `tests/test_venv_pip_wheel.py`: offline `venv` + `ensurepip` + `pip`
    wheel install + `.pyc` + `importlib.metadata` PASS.
- **Performance (`python3.12 tools/bench.py --rounds 7`, Linux x86-64,
  24 CPUs, Blood 0.0.25, Python 3.12.3, commit `7cf938c`, median of 7 runs,
  measured under shared host load avg ~21):**
  - `startup_py` 11.33 ms (`1.18x`), `startup_pyc` 11.81 ms (`0.92x`),
    `compile_100fn` 12.31 ms (`0.93x`), `mt_4threads` 27.61 ms (`1.29x`),
    `dict_list` 17.10 ms (`1.20x`), `str_fmt` 18.06 ms (`0.91x`),
    `gen_itertools` 20.33 ms (`0.90x`), `int_loop` 36.24 ms (`1.21x`),
    `oop_dispatch` 22.08 ms (`0.79x`), `float_math` 25.78 ms (`0.92x`),
    `fib_rec` 28.83 ms (`0.62x`), **7-workload single-threaded compute
    geomean `0.91x`**.
- **Conclusion:** Conformance jumped by **+47 curated CPython 3.12 suites**
  (`313 → 360`, **359 / 360** 100% OK, **+5,102** passing cases, **0**
  failures across all 360 suites), with full `test_ssl`, all 7 CJK codec
  suites, and end-to-end `venv` + `pip` pure-Python wheel installation
  working cleanly.

## Milestone 14: Crashers, `--no-pyc` compiler parity, C-API runner filter, and core conformance wave

- **Goal:** Eliminate all 3 remaining active crashers, achieve 0 regressions
  under `tools/difftest.py --no-pyc` (gating both default and `--no-pyc`
  modes in CI), add an audited `_testcapi`-only method filter in
  `tools/run_cpython_tests.py` (never touching `stdlib/` or shipping fake
  C-API modules), and burn down high-ROI near-zero-failure core CPython
  suites.
- **Changes (`3d9ab60`..`517a3a1`):**
  - **Audited C-API runner filter & curation (`3d9ab60`, `517a3a1`):**
    added `CAPI_SKIP_TESTS` (11 audited `_testcapi`-only test methods),
    `has_no_debug_ranges = lambda: False`, and per-worker
    `tempfile.TemporaryDirectory()` isolation in `tools/run_cpython_tests.py`,
    immediately curating 12 newly 100%-OK suites (`360 → 372`:
    `test_compileall`, `test_int`, all 7 `test_lib2to3.*`, `test_sys`,
    `test_syslog`, `test_threading`).
  - **All 3 active crashers eliminated (`2a4105f`):** fixed
    `classmethod_descr_get` (`src/pyo/descr.blood`), reentrant
    `type_set_bases` (`src/pyo/typenew.blood`), and iterative expression
    spine unwinding & virtual depth guards across `src/comp/{parse,symtable,compile}.blood`.
  - **Full `--no-pyc` compiler parity & CI gate (`0d5c0b0`, `234adb6`,
    `5e1ef41`, `d91602a`):** fixed all 20 `--no-pyc` compiler regressions
    — PEP 563/649 annotations, `AnnAssign` targets, unparse/raw f-strings,
    PEP 695 `__classdict__` scoping & `LOAD_FROM_DICT_OR_*`, nested and
    class-body inlined comprehensions, dead bare-constant stripping, exact
    numeric constant folding, `in`-RHS `frozenset`/`tuple` folding,
    constant default folding & qualnames, `reorder_fast_locals`, `OP_NOP`
    line-table parity, `FB_WITH` spans, cold comprehension cleanup, PEP 709
    async comprehension inlining, and `OP_RETURN_CONST` jump threading.
    Unlocked `test_pep695_scoping` (`tests/passing.txt`) and
    `test.test_listcomps` (`372 → 373`); added `tools/difftest.py --no-pyc`
    to `.github/workflows/ci.yml`.
  - **High-ROI core CPython suites (`1e03dbd`..`2d5ae13`, `373 → 383`):**
    cleared 10 more major core suites to 100% OK:
    * `test_code` (20/20), `test_type_params` (90/90), `test_posix`
      (132/132, priority-101 `bp_record_closed_stdio` /
      `bp_restore_closed_stdio`), `test_os` (285/285, cached `readdir`
      `d_ino`, `ScandirIterator.tp_finalize`, `HAVE_GETRANDOM`).
    * `test_cmd_line` (43/43, `-R`, `PYTHONDEBUG`/`PYTHONVERBOSE`,
      `-X int_max_str_digits`, `sys.displayhook` backslashreplace) and
      `test_builtin` (108/108, `inherit_slots`, `type` name/doc validation,
      `dict_merge`, `_locale.getencoding()`).
    * `test_asyncio.test_futures` (181/181), `test_pdb` (88/88, preserving
      `f_trace` on generator resume & seeding `F_TRACE_LINE`),
      `test_traceback` (156/156, PEP 442 weakref-staged module shutdown,
      multiline `attr_load_span`, assertion/binop/unindent/multiline
      `SyntaxError` carets), and `test_audit` (19/19, PEP 578 hooks &
      `__cantrace__` tracing suppression; also unlocked
      `test_posix_select_fcntl_syslog_gaps` in `tests/passing.txt`).
  - **3-way fresh-eyes self-review & GC/trashcan UAF fix (`865f43c`,
    `05701ca`, `4b9ad73`, `e3d9cb1`):** resolved all 19 review findings
    across VM/CLI/object model, compiler, and FFI/modules; fixed
    `sys.meta_path = None` shutdown ordering (`test_shutdown_gc_modules`),
    comprehension iterator spans (gh-119704), daemon-thread-safe Stage 3
    shutdown (`test_threading`), and a real trashcan/GC use-after-free in
    `obj_dealloc`/`gc_delete_garbage` uncovered by `test_lib2to3.test_fixers`.
- **Conformance (`517a3a1`):**
  - `blood lint`: **0 warnings**; `blood test`: **451 / 451** passed.
  - `tools/difftest.py`: **1,326 / 1,410** passed (**94.0%**, 0 regressions);
    `tools/difftest.py --no-pyc`: **1,325 / 1,409** passed (**94.0%**, 0
    regressions).
  - `tools/run_cpython_tests.py`: **30,053** passing cases across **383**
    unmodified CPython `Lib/test/` suites (**382 / 383** 100% OK, **0**
    failures, 0 crashes/timeouts; only `test_sqlite3` has 6 `_testcapi`
    import errors).
- **Performance (`python3.12 tools/bench.py --rounds 7`, Linux x86-64,
  24 CPUs, Blood 0.0.25, Python 3.12.3, commit `517a3a1`, median of 7 runs):**
  - `startup_py` 10.34 ms (`0.90x`), `startup_pyc` 13.10 ms (`0.84x`),
    `compile_100fn` 12.40 ms (`1.06x`), `mt_4threads` 22.41 ms (`1.52x`),
    `dict_list` 20.08 ms (`0.86x`), `str_fmt` 17.57 ms (`0.94x`),
    `gen_itertools` 19.71 ms (`0.98x`), `int_loop` 33.61 ms (`1.31x`),
    `oop_dispatch` 21.73 ms (`0.75x`), `float_math` 23.63 ms (`1.00x`),
    `fib_rec` 29.25 ms (`0.63x`), **7-workload single-threaded compute
    geomean `0.90x`**.
- **Conclusion:** Eliminated all 3 active crashers and all 20 `--no-pyc`
  compiler regressions (gating both difftest modes in CI), fixed a real
  trashcan/GC use-after-free, and added **+23 curated CPython 3.12 suites**
  (`360 → 383`, **382 / 383** 100% OK, **+2,281** passing cases to
  **30,053** total).

## Milestone 15: SipHash-1-3, PEP 688, asyncio Tasks, descriptors, and introspection burn-down (`383 → 394` suites, **31,854** passing cases)

- **Hypothesis:** Burning down the highest-ROI remaining in-scope CPython
  3.12 suites (`test_hash`, `test_buffer`, `test_asyncio.test_{tasks,taskgroups,eager_task_factory}`,
  `test_exceptions`, `test_type_comments`, `test_pydoc`, `test_inspect`,
  `test_descr`, and `test_long`) closes major semantic gaps across hashing,
  PEP 688 buffers, asyncio tasks, compiler version gating, descriptors/MRO,
  and introspection while keeping 0 regressions.
- **Method:** Implement each subsystem cleanly in bisectable commits on
  `updates`, run a 3-way fresh-eyes self-review across `16d8b01..HEAD`
  (Core VM/Object Model, Compiler/Lexer/Parser, Modules/Main/Tools), fix
  all 22 findings, and validate with `blood lint`, `blood test`, all 7
  codegen checks, C11 signed/unsigned-char lint, `difftest.py` (both
  `--no-pyc` and `.pyc`), the full 394-suite `run_cpython_tests.py` sweep,
  and un-niced `tools/bench.py --rounds 7`.
- **Key deliverables (`a2c06f6`..`9bdee13`):**
  - **SipHash-1-3 & `lcg_urandom` (`a2c06f6`):** added 16-byte seed
    derivation (`G_HASH_SEED1`) and word-aligned CPython 3.12 SipHash-1-3
    over UCS-1/2/4 `str`, `bytes`, and `memoryview`, clearing
    `test.test_hash` (30/30 OK) and unlocking `tests/test_siphash_tuplehash.py`.
  - **PEP 688 buffer protocol (`351904a`):** wired `WK_BUFFER` directly to
    the defining type's native `bf_getbuffer` (avoiding `super().__buffer__`
    recursion), added `WK_RELEASE_BUFFER` wrapper descriptors and
    `MVF_NO_COPY` temporary release views (`memoryview_for_release`), and
    cleared `test.test_buffer` (15/15 OK).
  - **Asyncio `Task` & live frame GC tracking (`2e70423`):** gated
    `eager_start` on `loop.is_running()`, cleared `TASK_CORO` on eager
    completion, tracked caught `CancelledError` (`TASK_CANCELLED_EXC`),
    logged pending-destroyed tasks in `fut_finalize`, and stopped
    GC-tracking `FS_RUNNING` frames (matching CPython 3.12), clearing
    `test_asyncio.test_tasks` (951/951), `test_taskgroups` (86/86), and
    `test_eager_task_factory` (44/44) — **27 of 28** non-Windows
    `test_asyncio` submodules now 100% OK.
  - **`SyntaxError` offsets & `_feature_version` (`12020e5`, `8d41549`):**
    routed `SyntaxError` in `sys.excepthook` through native `excprint`,
    fixed decimal underscore / continuation / UTF-8-in-string / f-string
    and list missing-comma spans (`test.test_exceptions` 89/89 OK), and
    wired `compile(..., _feature_version=...)` through lexer and parser
    plus duplicate def type-comment checks (`test.test_type_comments`
    16/16 OK).
  - **`__text_signature__`, `member_descriptor`, & raw tokenize (`d3b8bdc`):**
    emitted unmatched/mismatched closing delimiters in raw `_tokenize`
    mode, replaced `T_STRUCTSEQ_DESCR` with standard `T_MEMBER_DESCR`,
    installed `timedelta.{days,seconds,microseconds}` as `MB_I64_RO`
    `member_descriptor`s, fixed reassigned `wrapper_descriptor` slot
    dispatch, and populated `__doc__`/`__text_signature__` metadata
    (`test.test_pydoc` 94/94 OK, `test.test_inspect` 296/296 OK).
  - **Descriptors, MRO safety, slot layouts, & `int.__sizeof__` (`0df391b`,
    `123adb8`):** enforced Carlo Verre's `object.__setattr__` check on
    types, `type_lookup_mut` for `DK_GENERAL` class dicts, `mro_check`
    solid-base validation (preventing crafted-MRO OOB writes), sorted
    `__slots__` / `compatible_for_assignment`, issue #5283 `subtype_dealloc`
    `tp` reload, `subtype_clear` `PRE_DICT` clearing, `property`
    `member_descriptor`s, `int.__sizeof__` basicsize alignment, and PEP 669
    `mon_seed_active_lines` (`test.test_descr` 143/143 OK, `test.test_long`
    37/37 OK, `test.test_monitoring` 46/66 → 61/66).
  - **3-way fresh-eyes self-review (`9bdee13`):** fixed all 22 findings
    across `typeslots`, `buffer`, `descr`, `typeobj`, `typenew`, `eval`
    (`do_yield` GC tracking), `memoryview`, `monitoring_mod`, `asyncio_mod`,
    `lex`, `parse`, and `driver`.
- **Conformance (`9bdee13`):**
  - `blood lint`: **0 warnings**; `blood test`: **451 / 451** passed;
    all 7 codegen checks & C11 signed/unsigned-char checks clean;
    `tools/check_stdlib_compile.py`: **755 / 755**.
  - `tools/difftest.py`: **1,326 / 1,409** passed (**94.1%**, 0 regressions);
    `tools/difftest.py --no-pyc`: **1,326 / 1,409** passed (**94.1%**, 0
    regressions).
  - `tools/run_cpython_tests.py`: **31,854** passing cases across **394**
    unmodified CPython `Lib/test/` suites (**393 / 394** 100% OK, **0**
    failures, 0 crashes/timeouts; only `test_sqlite3` has 6 `_testcapi`
    import errors).
- **Performance (`python3.12 tools/bench.py --rounds 7`, Linux x86-64,
  24 CPUs, Blood 0.0.25, Python 3.12.3, commit `9bdee13`, median of 7 runs):**
  - `startup_py` 12.46 ms (`0.80x`), `startup_pyc` 11.55 ms (`1.10x`),
    `compile_100fn` 13.17 ms (`1.04x`), `mt_4threads` 33.09 ms (`1.09x`),
    `dict_list` 19.83 ms (`0.94x`), `str_fmt` 20.54 ms (`0.83x`),
    `gen_itertools` 17.54 ms (`0.97x`), `int_loop` 35.30 ms (`1.33x`),
    `oop_dispatch` 22.26 ms (`0.72x`), `float_math` 25.41 ms (`0.89x`),
    `fib_rec` 30.55 ms (`0.61x`), **7-workload single-threaded compute
    geomean `0.88x`**.
- **Conclusion:** Added **+11 major CPython 3.12 suites** (`383 → 394`,
  **393 / 394** 100% OK, **+1,801** passing cases to **31,854** total),
  brought `difftest.py` and `difftest.py --no-pyc` into full parity at
  **1,326 / 1,409 (94.1%, 0 regressions)**, and verified zero lint warnings
  and zero memory/refcount regressions.

## A C function can call Python back on the calling thread (2026-12-31)

- **Hypothesis:** if a foreign call runs on a second stack of the same OS
  thread, a `libffi` closure can switch back to the interpreter, which runs
  the Python function and then resumes C. Blood code never has a C frame
  above it, and no helper thread is needed.
- **Method:** a C prototype called `qsort` through `ffi_call`, with a
  closure as the comparison function. It checked the thread identity,
  `errno` and the sorted result, nested calls inside callbacks, and ran on
  four threads at once. The first version switched with `swapcontext` and
  mapped a stack for each call; the second switched with a few lines of
  assembly and kept finished stacks for reuse.
- **Result:** no wrong result in 454,479 callbacks nested up to 5 deep, at
  `-O0`, `-O2` and `-O3`. Times are per callback, nested calls included,
  on a machine that was busy with other work:

  | Version | ns per callback |
  | --- | --- |
  | `swapcontext`, new stack per call | 1,667 to 1,736 |
  | Assembly switch, reused stacks | 59 to 138 |
  | CPython 3.12.3, whole `ctypes` callback | 176 |

- **Surprise:** `swapcontext` restores the signal mask, so it would undo a
  `pthread_sigmask` made through `ctypes`. The assembly switch leaves the
  mask and the rounding mode as C set them; a test confirms both.
- **Conclusion:** build `_ctypes` on the assembly switch, for x86-64 and
  arm64. A call needs the second stack only once a closure exists.
- **Limitation:** arm64 ran under `qemu`, with a plain C callback instead of
  `libffi`. A callback from a thread that C started is not covered; it has
  no interpreter waiting on it and needs a thread of its own.

## Opcode handlers must be kept out of `run` by name (2027-01-01)

- **Hypothesis:** the 2 to 3% that Blood 0.0.29 cost on `tools/bench.py`
  comes from more inlining into `run`, the dispatch loop.
- **Method:** the same source built by 0.0.28 and 0.0.29 (`--release`),
  compared by `perf stat`, by disassembly of `run`, and by `bench.py
  --rounds 21` with each binary in either position, because the first of a
  pair runs slightly slower.
- **Result:** 0.0.29 inlined 39 more functions into `run`, all but a few
  of them opcode handlers with one caller:

  | Build | Instructions in `run` | Compute geomean against 0.0.28 |
  | --- | --- | --- |
  | 0.0.28 | 1,939 | 1.00x |
  | 0.0.29 | 4,796 | 0.98x |
  | 0.0.29, handlers `@inline(never)` | 2,127 | 0.99x to 1.01x |

  An integer loop ran 2.8% more instructions before the change and 0.7%
  more after it. Re-measuring both plain `--release` and PGO
  (`tools/pgo.sh`) on Blood 0.0.29 after the `@inline(never)` fix
  (`bench.py --rounds 21`, commit `3b0dacd`, against CPython 3.12.3):

  | Build (Blood 0.0.29) | Compute geomean | Function-level | Single-op | `mt_4threads` | `startup_py` |
  | --- | --- | --- | --- | --- | --- |
  | Plain `--release` | 1.00x | 0.98x | 0.84x | 1.60x | 1.14x |
  | PGO (`tools/pgo.sh`) | 1.04x | 1.03x | 0.91x | 1.65x | 1.24x |

- **Conclusion:** mark every `op_*` handler `@inline(never)`. The loop
  was compact before only because the inliner happened to leave them out,
  and PGO adds 4 to 8% across compute, function-level, and single-op
  geomeans on top of 0.0.29 plain release.
