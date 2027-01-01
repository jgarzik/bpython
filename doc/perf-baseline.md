# Historical performance baseline

These results describe the Blood 0.0.26 experiments. For current numbers,
see the [README](../README.md#performance) and the
[measurement protocol][protocol].
The new regression checks compare two bpython revisions. The tables
below compare bpython with CPython.

[protocol]: experiments.md#interpreter-specialization-and-standard-codecs

Measured 2026-12-29 on Intel Core Ultra 9 285K, Blood 0.0.26,
CPython 3.12.3, pinned to core 0. pyperformance 1.14.0 / pyperf 2.11.
The original runs used `python3.12 tools/bench_perf.py` (pyperf subset) and
`python3.12 tools/bench.py` (startup + op costs). Ratios are
CPython time / bpython time; below 1.0x means bpython is slower.

## pyperf subset (startup excluded)

| Benchmark | CPython s | bpython s | Ratio |
|---|---|---|---|
| pidigits | 0.1129 | 0.1577 | 0.72x |
| spectral_norm | 0.0414 | 0.0810 | 0.51x |
| nbody | 0.0421 | 0.0991 | 0.43x |
| richards | 0.0183 | 0.0531 | 0.34x |
| fannkuch | 0.1462 | 0.5138 | 0.28x |
| json_dumps | 0.0040 | 0.0160 | 0.25x |
| raytrace | 0.1317 | 0.5025 | 0.26x |
| deltablue | 0.0016 | 0.0066 | 0.24x |
| telco | 0.0025 | 0.0124 | 0.20x |
| **Geomean (41 variants)** | | | **0.29x** |

## bench.py (whole process, includes startup)

| Workload | Ratio |
|---|---|
| startup_py | 0.90x |
| 7-workload compute geomean | 0.64x |
| function-level geomean | 0.63x |
| single-operation geomean | 0.56x |

The baseline showed a larger gap in compute workloads than in startup.

## After Phases 1-6

- Embedded bootstrap + `merge_const` hash: startup 1.24x.
- PGO default build: compute geomean 0.64x -> 0.70x.
- Shared attribute layout cache: op geomean 0.80x -> 0.88x.
- Subscript/iteration fast paths: op geomean 0.88x -> 1.03x on
  the 7-workload set.

## Questions deferred at the checkpoint

- Light frames (Phase 7): the frame pool already serves the hot
  path; full light frames need frame-object materialization
  discipline across tracebacks/generators.
- Masked power-of-two heap (Phase 8): IPC is already 5.5+, so
  bounds checks are mostly absorbed; spike only if the checkpoint
  misses.
- `decimal`/`json` tuning (Phase 9): revisit after the checkpoint.

## Checkpoint (after Phases 1-6)

11-program subset, pinned core 0:

| Benchmark | Baseline | Checkpoint |
|---|---|---|
| richards | 0.34x | 0.35x |
| nbody | 0.43x | 0.53x |
| fannkuch | 0.28x | 0.61x |
| **Geomean (11)** | **0.29x** | **0.39x** |

Both `richards` and `nbody` fell below the 0.6x target at this checkpoint.

## Phase 7 verdict

Borrowing `F_CODE` on pool-hit frames is unsafe: replacing
`__code__` mid-call frees the code the frame still points at.
A pool hit avoids allocation. A lazy frame must retain its original
code when materialized.
