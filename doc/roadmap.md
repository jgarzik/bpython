# Roadmap

Remaining work, in priority order. Completed milestones live in git
history and [doc/experiments.md](experiments.md). Each milestone ends
with a fresh-eyes review of `main..updates` and a full dual-arch CI
run.

## 1. Conformance burn-down

Current state: `tools/difftest.py` passes **1,406 / 1,454** (96.7%,
0 regressions, both `.pyc` and `--no-pyc` modes, gated in CI) and
`tools/run_cpython_tests.py` passes **36,005** cases across **413**
suites, with 12 failures and 8 errors. Remaining:

- 48 differential failures in `tests/passing.txt`'s complement.
- Bytecode: about 40% of stdlib functions compile to exactly CPython's
  code. The largest gaps are `LOAD_FAST` for locals known to be assigned
  (bpython emits `LOAD_FAST_CHECK`), jumps on `not x` and `x is None`, and
  the unreachable handler of `try: pass` with a `finally`.
- Static type dicts: many attributes that CPython exposes as member
  descriptors are getset descriptors here, and most built-in types lack
  their `__doc__`. Extend `tools/members.txt` for the former.
- `test_importlib`: `test_incomplete_multi_phase_init_module` loads an
  extension module in a second interpreter of the process.
- `test_zoneinfo`: five `test_folds_and_gaps` cases get `LMT` where `GMT`
  is expected.
- `test_sys_settrace`: `test_try_in_try` sees other line events, in four
  classes.
- `test_doctest`: `test_DocTestFinder.non_Python_modules` fails.
- Five tests in `RACY_TESTS` of the runner fail now and then. They depend on
  the GIL to order two threads, and CPython fails them too if one is delayed.
- Six `test_sqlite3` errors, all `_testcapi` imports, and one `test_ioctl`
  crash needing `/dev/tty`.
- 13 audited `_testcapi` methods skipped by the runner.
  `test__xxsubinterpreters` and `test__xxinterpchannels` import
  `_testcapi`, for `get_crossinterp_data` and `restore_crossinterp_data`.
- `test_ctypes`: one case of `test_values` needs the C tables of frozen
  modules (`_PyImport_FrozenBootstrap`) and `_imp._frozen_module_names`.
  `test_threading` needs `PyThreadState_SetAsyncExc` and
  `PyGILState_Ensure` for two cases.
- `test_io`, which the runner does not include: about 40 failures in the
  tests of the C classes, most of them in the `Buffered*` classes and
  `TextIOWrapper`. In `CSignalsTest`, an alarm of one test can arrive after
  it and end the run.
- `threading.active_count()` grows with every C thread that calls Python
  back. CPython reuses thread idents, so a new `_DummyThread` replaces the
  one of a finished thread; bpython idents are never reused.
- Unrun `regrtest` candidates: `test_capi`, `test_cext`, `test_cppext`,
  `test_embed`, `test_xxlimited`, `test_decimal`, `test_io`, `test_import`, `test_dis`, `test_marshal`,
  `test_monitoring`, `test_faulthandler`, `test_gdb`, `test_idle`,
  `test_tkinter`, `test_ttk`, `test_turtle`, `test_dtrace`,
  `test_lltrace`, `test_peepholer`, `test_perfmaps`, `test_asdl_parser`,
  `test_peg_generator`, `test_regrtest`, `test_crashers`,
  `test_dict_version`, `test_type_cache`, `test_types`,
  `test_math_property`, `test_bytes`, `test_call`, `test_fileutils`,
  `test_devpoll`, `test_kqueue`, `test_launcher`, `test_sysconfig`, plus
  Windows and legacy suites.
- Most native functions, methods and types have no `__doc__`. A table made
  from CPython could fill them all, as `socket_docs.blood` does for one
  module.
- Opt-in local tiers: `--network` (live-network suites) and
  `--bigmem` (multi-GB `test_bigmem`, `test_largefile`,
  `test_bigaddrspace`, `test_zipfile64`), never enabled in CI.
- Unit tests for pure-Blood helpers (`Val`, allocator,
  `decimal_core`, `math_special`, `hashlib_core`).

### Missing modules and subsystems

Every one of these is part of Python 3.12 and wanted. In order:

1. The rest of the C API ([design](c-api.md)). Extension modules load with
   both kinds of initialization and can define types from a spec, but only a
   few functions exist: those that `_ctypes_test`, `_testsinglephase` and
   `_testmultiphase` import, and most of those for modules, dicts, errors and
   types. Missing are:
   - extension modules in more than one interpreter of a process;
   - static types (`PyType_Ready`), and the slots of built-in types, which are
     NULL in their structs, with `PyType_GetSlot`;
   - `tp_alloc`, `tp_vectorcall_offset`, `am_send` and `bf_getbuffer` of a type
     from C, which the interpreter does not call;
   - the formats of `PyArg_ParseTuple` other than `s`, `z`, `i`, `l` and `O`,
     which fail with `SystemError`;
   - lists that C code changes through macros;
   - references from C in the shortcuts for frames and `tee` objects that
     have only one reference;
   - 519 of the 627 functions and variables that `_testcapi`,
     `_testinternalcapi`, `_testbuffer`, `_testclinic`, `_testmultiphase`,
     `_testsinglephase`, `xxlimited` and `xxsubtype` import.
2. `_tkinter` with `tkinter` and `idlelib`.

## 2. Performance

Single-threaded compute geomean is **0.88x** (commit `9bdee13`);
`fib_rec` (0.61x) and `oop_dispatch` (0.72x) lag. `mt_4threads` is
1.09x. Profile with `blood profile bpython.main --release --sample
--lines` on `tools/bench.py` workloads and record results in
[doc/experiments.md](experiments.md). Evaluate `--lto thin`,
`--opt 3`, and PGO, and reduce per-object lock contention under
heavy multi-threaded workloads.

Socket calls that move much data take about twice as long as CPython's: a
call zeroes a buffer, and copies between it and the heap. Let the shim read
and write the words of a `bytes` object directly.

## 3. Code generation and structural cleanup

- `@layout` annotation in `tools/gen.py` to generate field offsets,
  `type_spec`, `tp_traverse`/`tp_clear`/`tp_dealloc`, and member
  getters.
- `@forward` native and slot-table generation (`weakref.blood`,
  `typeslots.blood`) and a unified AST node table (`pyast.blood`).
- Hoist shared module helpers into `src/modules/mod_util.blood`,
  split oversized functions (`sre_match_inner`, `upk_load_impl`,
  `visit_stmt`, `compile_expr`), and replace closed integer code
  families with enums.
- Unify duplicated `str`/`bytes` search and method logic.

## 4. Blood toolchain follow-up

Pinned at Blood `0.0.28` (`package.blood`):

- Run `blood rewrite --pass explicit-visibility` (or a scripted
  sweep) for explicit `pub`/`priv` before bare visibility flips to
  private.
- Enable `blood test --release --tsan` in CI and update CI caching
  for `~/.cache/blood/v1/ws/`.

## 5. Blood idiom audit

An audit of the code against Blood's style guide found bugs and places
where the type system could do work that is now done by care. In order:

- Startup: find a zipapp by its end-of-file directory, and never run the
  main script from an unchecked `__pycache__` file.
- Limits: calls with more than about 65,000 arguments, the 1 GiB heap, and
  exhaustion that ends the process instead of raising `MemoryError`.
- Quadratic time: scope and symbol lookup in `symtable.blood`, exception
  regions in `emit.blood`, `s += x` on a local, and full collections that
  come too often. Add a scaling check with each fix.
- Types for closed sets and ids: `G_*` slots as an `Ordinal` enum, typed
  AST ids, `Option` in place of flags and sentinels, handles for FFI
  pointers.
- `linear` lock guards and a `detached` wrapper, then a benchmarked trial
  of `linear` owned references in one module.
- Methods in place of name prefixes for `Parser`, `Lexer`, `AstArena` and
  `Emitter`, together with the visibility sweep of section 4. This needs
  a change to the prefix rule in `CONTRIBUTING.md`.
- Merge copied helpers and narrow `needs { Sys }` where code never touches
  Python objects, as files are changed.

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
