# Experiments

Measurements behind design decisions. Each entry states the hypothesis,
what was measured, and what it showed. Host for all entries: Linux x86-64,
24 cores, Blood 0.0.20, release builds unless noted.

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
