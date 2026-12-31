# Roadmap

Remaining work, in priority order. Completed milestones live in git
history and [doc/experiments.md](experiments.md). Each milestone ends
with a fresh-eyes review of `main..updates` and a full dual-arch CI
run.

## 1. Conformance burn-down

Current state: `tools/difftest.py` passes **1,342 / 1,412** (95.0%,
0 regressions, both `.pyc` and `--no-pyc` modes, gated in CI) and
`tools/run_cpython_tests.py` passes **34,687** cases across **406**
suites. Remaining:

- 70 differential failures in `tests/passing.txt`'s complement.
- Bytecode: about 40% of stdlib functions compile to exactly CPython's
  code. The largest gaps are `LOAD_FAST` for locals known to be assigned
  (bpython emits `LOAD_FAST_CHECK`), jumps on `not x` and `x is None`, and
  the unreachable handler of `try: pass` with a `finally`.
- Static type dicts: many attributes that CPython exposes as member
  descriptors are getset descriptors here, and most built-in types lack
  their `__doc__`. Extend `tools/members.txt` for the former.
- One real CPython failure: `test_builtin`
  `PtyTests.test_input_no_stdout_fileno`.
- Six `test_sqlite3` errors, all `_testcapi` imports (C-API
  exclusion), and one `test_ioctl` crash needing `/dev/tty`.
- 13 audited `_testcapi` methods skipped by the runner.
- Unrun `regrtest` candidates: `test_capi`, `test_ctypes`,
  `test_cext`, `test_cppext`, `test_embed`, `test_xxlimited`,
  `test_interpreters`, `test__xxsubinterpreters`,
  `test__xxinterpchannels`, `test_decimal`, `test_io`,
  `test_socket`, `test_import`, `test_dis`, `test_marshal`,
  `test_monitoring`, `test_faulthandler`, `test_gdb`, `test_idle`,
  `test_tkinter`, `test_ttk`, `test_turtle`, `test_dtrace`,
  `test_lltrace`, `test_peepholer`, `test_perfmaps`,
  `test_asdl_parser`, `test_peg_generator`, `test_regrtest`,
  `test_crashers`, `test_dict_version`, `test_type_cache`,
  `test_types`, `test_math_property`, `test_bytes`, `test_call`,
  `test_fileutils`, `test_devpoll`, `test_kqueue`, `test_launcher`,
  `test_sysconfig`, `test__locale`, plus Windows and legacy suites.
- Opt-in local tiers: `--network` (live-network suites) and
  `--bigmem` (multi-GB `test_bigmem`, `test_largefile`,
  `test_bigaddrspace`, `test_zipfile64`), never enabled in CI.
- Unit tests for pure-Blood helpers (`Val`, allocator,
  `decimal_core`, `math_special`, `hashlib_core`).

## 2. Performance

Single-threaded compute geomean is **0.88x** (commit `9bdee13`);
`fib_rec` (0.61x) and `oop_dispatch` (0.72x) lag. `mt_4threads` is
1.09x. Profile with `blood profile bpython.main --release --sample
--lines` on `tools/bench.py` workloads and record results in
[doc/experiments.md](experiments.md). Evaluate `--lto thin`,
`--opt 3`, and PGO, and reduce per-object lock contention under
heavy multi-threaded workloads.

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

## Known platform and stdlib limits

- **Allocator page return:** freed blocks recycle across threads
  via `G_GLOBAL_FREE` and `G_BUMP_FREE`, but committed pages are
  not unmapped back to the OS.
- **C-API-only / intentionally omitted modules:** `_testcapi`,
  `ctypes`, `_tkinter`/`idlelib`, `_xxsubinterpreters`,
  non-Linux platform modules (`winreg`, `msvcrt`, `_scproxy`,
  `vms`), and deprecated-in-3.12 legacy modules (`audioop`,
  `ossaudiodev`, `nis`, `spwd`, `_crypt`). Optional GPL-licensed
  libraries (`_gdbm`, `_dbm`, `readline`) load via runtime
  `dlopen` with zero link-time dependency.
- **`_socket`:** omits `AF_ALG`, `AF_CAN`, and `SOCK_RAW`.
- **Process / OS / signals:** STW-safe multithreaded
  `os.fork()`/`forkpty()`, async-signal-safe C11
  `_posixsubprocess.fork_exec()` (including `preexec_fn`,
  `pass_fds`, `uid`/`gid`/`extra_groups`, `umask`),
  `posix_spawn*`, `*xattr`, `copy_file_range`/`splice`, `pipe2`,
  `closerange`, `sysconf`/`confstr`, OS-backed `mmap(2)`,
  `_posixshmem`, `_multiprocessing.SemLock`, `_zoneinfo`,
  `_elementtree`, `_curses`/`_curses_panel`, `_opcode`, and
  `_statistics` are implemented.
