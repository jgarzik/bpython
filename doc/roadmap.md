# Roadmap

Remaining work, in priority order. Completed milestones live in git
history and [doc/experiments.md](experiments.md). Each milestone ends
with a fresh-eyes review of `main..updates` and a full dual-arch CI run.

## 1. Conformance burn-down

- Burn down remaining failures in `tools/difftest.py` (currently
  1,316 / 1,406 passing, 93.6%) and the 4 remaining non-OK curated
  unmodified CPython `Lib/test/` suites (`test_zoneinfo`: 1 static-type
  `gc.is_tracked` fail / 0 err; `test_sqlite3`: 0 fail / 6 `_testcapi`
  import errors — `test_backup`, `test_factory`, and `test_types` are
  100% OK; `test_xml_etree_c`: 2 fail / 0 err; `test_ssl`: 27 fail /
  7 err; **193 / 197** curated suites are 100% OK with **18,706** passing
  cases and 0 crashes/timeouts, including 100% of `test_thread`,
  `test_threading` (206/206 non-`_testcapi`), `test_threading_local`,
  `test_threadedtempfile`, `test_threadsignals`, `test_fork1`,
  `test_queue`, `test_sched`, `test_signal`, `test_concurrent_futures`,
  `test_multiprocessing_fork`, `test_multiprocessing_forkserver`,
  `test_multiprocessing_spawn`, and `test_multiprocessing_main_handling`).
- Drive larger remaining stdlib suites (`test_datetime`, `test_decimal`,
  `test_pickle`, `test_tarfile`, `test_selectors`, `test_logging`,
  `test_subprocess`, `test_socket`, `test_posix`) toward 100% OK and add
  them to `tools/run_cpython_tests.py`.
- Add unit tests for pure-Blood core/module helpers (`Val`, allocator,
  `decimal_core`, `math_special`, `hashlib_core`).

## 2. Performance (next measurement-driven wave)

Continue profiling with `blood profile bpython.main --release --sample
--lines` on `tools/bench.py` workloads and record results in
[doc/experiments.md](experiments.md):

- Focus on the remaining sub-1.0x single-threaded workloads (`fib_rec`
  0.65x, `oop_dispatch` 0.85x; 7-workload compute geomean is currently
  1.01x and `mt_4threads` is 1.47x) and keep `import site` startup ahead
  of CPython (8.76 ms vs 9.59 ms).
- Evaluate release build flags (`--lto thin`, `--opt 3`, PGO) and reduce
  per-object lock contention under heavy multi-threaded workloads.

## 3. Code generation and structural cleanup

- `@layout` annotation in `tools/gen.py` to generate field offsets,
  `type_spec`, `tp_traverse`/`tp_clear`/`tp_dealloc`, and member getters.
- `@forward` native and slot-table generation (`weakref.blood`,
  `typeslots.blood`) and unified AST node table generation (`pyast.blood`).
- Hoist shared module helpers into `src/modules/mod_util.blood`, split
  oversized functions (`sre_match_inner`, `upk_load_impl`, `visit_stmt`,
  `compile_expr`), and replace closed integer code families with enums.
- Unify duplicated `str`/`bytes` search and method logic.

## 4. Blood v0.0.25+ toolchain follow-up

Pinned at Blood `0.0.25` (`package.blood`) with `std.sys.Thread` replacing
`PoolTasks`:

- Run `blood rewrite --pass explicit-visibility` (or scripted sweep) for
  explicit `pub`/`priv` before bare visibility flips to private.
- Enable `blood test --release --tsan` in CI and update CI caching for
  `~/.cache/blood/v1/ws/`.

## Known platform and stdlib limits

- **Allocator page return:** freed blocks recycle across threads via
  `G_GLOBAL_FREE` and `G_BUMP_FREE`, but committed pages are not unmapped
  back to the OS.
- **C-API-only / intentionally omitted modules:** `_testcapi`, `ctypes`,
  `_tkinter`, `_xxsubinterpreters`, and deprecated-in-3.12 legacy modules
  (`audioop`, `ossaudiodev`, `nis`, `spwd`, `_crypt`). Optional
  GPL-licensed libraries (`_gdbm`, `_dbm`, `readline`) are supported via
  runtime `dlopen` with zero link-time dependency.
- **`_socket`:** omits `AF_ALG`, `AF_CAN`, and `SOCK_RAW`; `AF_INET`,
  `AF_INET6`, `AF_UNIX` (including Linux abstract names), `sendmsg`/
  `recvmsg`/`recvmsg_into` (`SCM_RIGHTS`), in-place `connect(2)`, and
  `getpeername(2)` are implemented.
- **Process / OS / signals:** STW-safe multithreaded `os.fork()`/
  `forkpty()`, async-signal-safe C11 `_posixsubprocess.fork_exec()`
  (including `preexec_fn`, `pass_fds`, `uid`/`gid`/`extra_groups`,
  `umask`), `posix_spawn*`, `*xattr`, `copy_file_range`/`splice`,
  `pipe2`, `closerange`, `sysconf`/`confstr`, OS-backed `mmap(2)`,
  `_posixshmem`, `_multiprocessing.SemLock`, `_zoneinfo`, `_elementtree`,
  `_curses`/`_curses_panel`, `_opcode`, and `_statistics` are
  implemented.
