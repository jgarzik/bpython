# Roadmap

Remaining work, in priority order. Completed milestones live in git
history and [doc/experiments.md](experiments.md). Each milestone ends
with a fresh-eyes review of `main..updates` and a full dual-arch CI
run.

## 1. Conformance burn-down

The [conformance table](../README.md#conformance) separates Linux CI
from the local CPython survey. At `f61b663`, 46 runnable
cases differed from CPython in each CI configuration. The runner excludes
cases that fail under the reference interpreter. See `tests/passing.txt` for
the regression floor.

The local CPython 3.12.3 comparison has 34 gaps outside the regression
floor. Each file appears once under its primary subject. A file can
exercise several defects.

| Area | Files | Example |
| --- | ---: | --- |
| Compiler and tokenization | 10 | Named expressions in loop targets |
| Builtins and descriptors | 8 | Keyword names and type attributes |
| Tracing and diagnostics | 5 | Trace positions and exception reporting |
| Native modules and serialization | 4 | Pickle reductions and CSV |
| POSIX and subprocess | 2 | Fork arguments and audit events |
| Memory limits | 3 | Allocation failure and heap growth |
| Startup and streams | 1 | Syntax locations at startup |
| Mixed regression tests | 1 | AST validation and filename decoding |

Run `python3.12 tools/difftest.py --gaps DIR` to collect current differences
in a new directory. Run `python3.12 tools/difftest.py test_walrus_places`
to see the first differences. The local reference also differs on
`math.acosh` rounding, executable location and the zlib version check.
These three remain in the regression floor for CI.

The TLS 1.3 test `test_ssl.ThreadedTests.test_wrong_cert_tls13` can
receive a connection reset before the client reads the certificate
alert. When the peer closes before the first write, bpython and
CPython 3.12.16 both raise `ConnectionResetError`. The upstream test
expects an alert or EOF. Keep checking both orders with that test and
`tests/test_ssl_reset.py`.
See `tests/cpython_known_failures.txt` for other outstanding cases.

- Allocation failure still reaches the fatal heap path during container
  growth. A recoverable failure must leave the original object usable.
  Test recovery under address-space limits as well as large single requests.
- Marshal can restore tuple cycles through list items and dictionary
  values. Check nested immutable containers and streamed cycles beyond
  the early allocation budget separately.
- Bytecode: about 40% of stdlib functions compile to exactly CPython's
  code. The largest gaps are `LOAD_FAST` for locals known to be assigned
  (bpython emits `LOAD_FAST_CHECK`), jumps on `not x` and `x is None`, and
  the unreachable handler of `try: pass` with a `finally`.
- Static type dicts: many attributes that CPython exposes as member
  descriptors are getset descriptors here. Extend `tools/members.txt`
  to cover them.
- `test_idle_thread_reuse` can submit another task after the future
  publishes its result and before the worker signals that it is idle.
  Holding workers at that point produces three threads on both runtimes.
- Five tests in `RACY_TESTS` of the runner fail now and then. They depend on
  the GIL to order two threads, and CPython fails them too if one is delayed.
- Six `test_sqlite3` suites import `_testcapi` through `test_dbapi`.
  They need `INT_MAX` and `ULLONG_MAX` for blob boundary tests. Supplying
  those constants in an isolated run exposed further differences in
  transaction rollback, tracing and callbacks. Keep the cursor reentry
  check in `test_sqlite3_reentry` independent of that extension.
- 13 audited `_testcapi` methods skipped by the runner.
  `test__xxsubinterpreters` and `test__xxinterpchannels` import
  `_testcapi`, for `get_crossinterp_data` and `restore_crossinterp_data`.
- `test_threading` needs `PyThreadState_SetAsyncExc` and
  `PyGILState_Ensure` for two cases.
- `test_io`, which the runner does not include: about 40 failures in the
  tests of the C classes, most of them in the `Buffered*` classes and
  `TextIOWrapper`. In `CSignalsTest`, an alarm of one test can arrive after
  it and end the run.
- `threading.active_count()` grows with every C thread that calls Python
  back. CPython reuses thread idents, so a new `_DummyThread` replaces the
  one of a finished thread; bpython idents are never reused.
- `test_pickle_native_engine` still differs on cyclic objects in fast
  mode, persistent IDs, invalid reductions and file reads.
- In `test_marshal`, `InstancingTestCase.testInt` and `testFloat` expect
  version 2 to decode equal numbers as distinct objects. Equal immediate
  values share identity in bpython. See [the value layout](../DESIGN.md).
- Unrun `regrtest` candidates: `test_capi`, `test_cext`, `test_cppext`,
  `test_embed`, `test_xxlimited`, `test_io`, `test_import`, `test_dis`,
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
- Opt-in local tiers: `--network` (live-network suites) and
  `--bigmem` (multi-GB `test_bigmem`, `test_largefile`,
  `test_bigaddrspace`, `test_zipfile64`), never enabled in CI.

### Missing modules and subsystems

Every one of these is part of Python 3.12 and wanted. In order:

1. The rest of the C API ([design](c-api.md)). Extension modules load with
   both kinds of initialization and can define types from a spec, but only a
   few functions exist: those that `_ctypes_test`, `_testsinglephase`,
   `_testmultiphase` and `xxsubtype` import, and most of those for modules,
   dicts, errors and types. Missing are:
   - a single-phase module with state size -1 in two interpreters at a time;
   - `tp_alloc`, `tp_vectorcall_offset`, `am_send` and `bf_getbuffer` of a type
     from C, which the interpreter does not call;
   - the formats of `PyArg_ParseTuple` other than `s`, `z`, `i`, `l`, `O`, `S`
     and `U`, which fail with `SystemError`;
   - buffers of built-in types for C code, whose buffer slots are NULL;
   - lists that C code changes through macros;
   - references from C in the shortcuts for frames and `tee` objects that
     have only one reference;
   - 514 of the 627 functions and variables that `_testcapi`,
     `_testinternalcapi`, `_testbuffer`, `_testclinic`, `_testmultiphase`,
     `_testsinglephase`, `xxlimited` and `xxsubtype` import.
2. `_tkinter` with `tkinter` and `idlelib`.

## 2. Performance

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
- `@forward` native and slot-table generation (`weakref.blood`,
  `typeslots.blood`) and a unified AST node table (`pyast.blood`).
- Hoist shared module helpers into `src/modules/mod_util.blood`.
- Separate repeat and assertion handling in `sre_match_inner`.
  Preserve capture state across failed branches and backtracking.
- Unify duplicated `str`/`bytes` search and method logic.

## 4. Blood idiom audit

- Make heap exhaustion recoverable. The 1 GiB heap still ends the
  process when full. Raising `MemoryError` requires a fallible path
  from `heap_grow` through callers and room to report the error.
- Continue separating opaque host handles from integer values at
  native boundaries. Keep raw conversions in service implementations.

## Known platform and stdlib limits

- **Allocator page return:** freed blocks recycle across threads
  via `G_GLOBAL_FREE` and `G_BUMP_FREE`, but committed pages are
  not unmapped back to the OS.
- **Optional libraries:** `_gdbm`, `_dbm`, `readline` and `_crypt` load
  their library with `dlopen` at import, so none is needed to build or
  link.
- **Process / OS / signals:** STW-safe multithreaded
  `os.fork()`/`forkpty()`, async-signal-safe C11
  `_posixsubprocess.fork_exec()` (including `preexec_fn`,
  `pass_fds`, `uid`/`gid`/`extra_groups`, `umask`),
  `posix_spawn*`, `*xattr`, `copy_file_range`/`splice`, `pipe2`,
  `closerange`, `sysconf`/`confstr`, OS-backed `mmap(2)`,
  `_posixshmem`, `_multiprocessing.SemLock`, `_zoneinfo`,
  `_elementtree`, `_curses`/`_curses_panel`, `_opcode`, and
  `_statistics` are implemented.
