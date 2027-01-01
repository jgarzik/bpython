# Roadmap

Remaining work, in priority order. Completed milestones live in git
history and [doc/experiments.md](experiments.md). Each milestone ends
with a fresh-eyes review of `main..updates` and a full dual-arch CI
run.

## 1. Conformance burn-down

The [conformance table](../README.md#conformance) counts all modules
in CPython's test inventory. The separate
[project checks](../README.md#project-regression-checks) show one
runnable difference in each Linux CI configuration at `b049592`. See
`tests/passing.txt` for the regression floor.

`test_memory_exhausted` checks whether the interpreter recovers after
many small allocations, including cycles and allocations in a worker
thread. Lowering the address-space limit below the existing heap
reservation leaves no room for some native allocations. The VM needs
enough space to raise `MemoryError`, unwind and continue executing.

Run `python3.12 tools/difftest.py --gaps DIR` to collect current differences
in a new directory. Run `python3.12 tools/difftest.py test_memory_exhausted`
to inspect the remaining case. Local comparisons also depend on whether
the interpreter is installed under its prefix, the zlib headers used
at build time, the extension search path and optional socket features.

- Bytecode differences include `LOAD_FAST_CHECK` for locals known to
  be assigned and the unreachable handler of `try: pass` with a
  `finally`. The upstream `test_dis` suite imports compiler hooks from
  `_testinternalcapi` through `test.support.bytecode_helper`.
- Static type dicts: many attributes that CPython exposes as member
  descriptors are getset descriptors here. Extend `tools/members.txt`
  to cover them.
- `test_idle_thread_reuse` can submit another task after the future
  publishes its result and before the worker signals that it is idle.
  Holding workers at that point produces three threads on both runtimes.
- Five tests in `RACY_TESTS` of the runner fail now and then. They depend on
  the GIL to order two threads, and CPython fails them too if one is delayed.
- 13 audited `_testcapi` methods skipped by the runner.
  `test__xxsubinterpreters` and `test__xxinterpchannels` import
  `_testcapi`, for `get_crossinterp_data` and `restore_crossinterp_data`.
- `test_io`, which the runner does not include: about 40 failures in the
  tests of the C classes, most of them in the `Buffered*` classes and
  `TextIOWrapper`. In `CSignalsTest`, an alarm of one test can arrive after
  it and end the run.
- `threading.active_count()` grows with every C thread that calls Python
  back. CPython reuses thread idents, so a new `_DummyThread` replaces the
  one of a finished thread; bpython idents are never reused.
- Unrun `regrtest` candidates: `test_capi`, `test_cext`, `test_cppext`,
  `test_embed`, `test_xxlimited`, `test_io`, `test_import`,
  `test_monitoring`, `test_faulthandler`, `test_gdb`, `test_idle`,
  `test_tkinter`, `test_ttk`, `test_turtle`, `test_dtrace`,
  `test_lltrace`, `test_peepholer`, `test_perfmaps`, `test_asdl_parser`,
  `test_peg_generator`, `test_regrtest`, `test_crashers`,
  `test_dict_version`, `test_type_cache`, `test_types`,
  `test_math_property`, `test_bytes`, `test_call`, `test_fileutils`,
  `test_devpoll`, `test_kqueue`, `test_launcher`, `test_sysconfig`, plus
  Windows and legacy suites.
- Extend the generated built-in and socket documentation to other native
  modules. Check why `DocTestFinder` includes `builtins.open` here.

### Missing modules and subsystems

Every one of these is part of Python 3.12 and wanted. In order:

1. The rest of the C API ([design](c-api.md)). Extension modules load with
   both kinds of initialization and can define types from a spec.
   [NumPy 2.6.0](experiments.md#numpy-extension-loading) still fails to
   import. Remaining work includes
   - raised and handled exception state, argument parsing, value building,
     thread state and locks used by NumPy
   - a single-phase module with state size -1 in two interpreters at a time;
   - `tp_alloc`, `tp_vectorcall_offset`, `am_send` and `bf_getbuffer` of a type
     from C, which the interpreter does not call;
   - the formats of `PyArg_ParseTuple` other than `s`, `z`, `i`, `l`, `O`, `S`
     and `U`, which fail with `SystemError`;
   - direct access to buffer slots of built-in types from C;
   - lists that C code changes through macros;
   - references from C in the shortcuts for frames and `tee` objects that
     have only one reference;
   - many functions and variables that `_testcapi`,
     `_testinternalcapi`, `_testbuffer`, `_testclinic`, `_testmultiphase`,
     `_testsinglephase`, `xxlimited` and `xxsubtype` import
   - persistent `PyGILState_Ensure` attachment across calls from a
     foreign pthread.
2. `_tkinter` with `tkinter` and `idlelib`.

## 2. Performance

- Reduce allocation cost for independently decoded numbers while
  preserving [marshal identity](experiments.md#marshal-numeric-identity).

- Profile recursive call and return costs beyond simple integer guards.
  In the [64-round comparison][calls],
  `fib_rec` reached 0.91x CPython in plain release and 0.95x with PGO.
- Check instance dispatch with changing receiver types and descriptors.
  The module-level loop approached parity, but `oop_dispatch_fn` reached
  only 0.90x in plain release.
- Measure thread scaling across physical cores. The
  [README](../README.md#performance) pins the benchmark to one core.
  Use the same affinity, training inputs and reference interpreter when
  comparing builds.

[calls]: experiments.md#interpreter-specialization-and-standard-codecs

Socket calls that move much data take about twice as long as CPython's: a
call zeroes a buffer, and copies between it and the heap. Let the shim read
and write the words of a `bytes` object directly.

## 3. Code generation and structural cleanup

- `@layout` annotation in `tools/gen.py` to generate field offsets,
  `type_spec`, `tp_traverse`/`tp_clear`/`tp_dealloc`, and member
  getters.
- Unify the AST node table in `pyast.blood`.
- Hoist shared module helpers into `src/modules/mod_util.blood`.
- Unify duplicated `str`/`bytes` search and method logic.

## 4. Blood idiom audit

- Make heap exhaustion recoverable. The 1 GiB heap still ends the
  process when full. Raising `MemoryError` requires a fallible path
  from `heap_grow` through callers and room to report the error.
  Container growth must leave the original object usable on failure.
  Keep `test_out_of_memory_growth` passing under address-space limits.
- Continue separating opaque host handles from integer values at
  native boundaries. Keep raw conversions in service implementations.
