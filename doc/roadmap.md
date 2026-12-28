# Roadmap

Remaining work, in priority order. Completed milestones live in git
history and [doc/experiments.md](experiments.md). Each milestone ends
with a fresh-eyes review of `main..updates` and a full dual-arch CI run.

## 1. Conformance burn-down

- Burn down remaining failures in `tools/difftest.py` (currently
  **1,326 / 1,409** passing, **94.1%**, in both `.pyc` and `--no-pyc`
  modes, both gated in CI) and drive the remaining unmodified CPython
  `Lib/test/` suites to 100% OK (**393 / 394** curated suites are now
  100% OK with **31,854** passing cases, **0** failures, and 0
  crashes/timeouts; only `test_sqlite3` has 6 `_testcapi` import errors,
  and 12 audited `_testcapi` test methods are transparently skipped by
  `tools/run_cpython_tests.py`). Full `test_hash`, `test_buffer`,
  `test_asyncio` (27 of 28 non-Windows submodules including `test_tasks`,
  `test_taskgroups`, `test_eager_task_factory`, and `test_futures`),
  `test_exceptions`, `test_type_comments`, `test_pydoc`, `test_inspect`,
  `test_descr`, and `test_long` are now 100% OK alongside `test_os`,
  `test_posix`, `test_builtin`, `test_cmd_line`, `test_code`,
  `test_type_params`, `test_pdb`, `test_traceback`, `test_audit`,
  `test_threading`, `test_sys`, `test_syslog`, `test_int`,
  `test_compileall`, `test_listcomps`, and all 7 `test_lib2to3`
  submodules.
- Drive the remaining in-scope stdlib suites (`test_datetime`,
  `test_decimal`, `test_pickle`, `test_pickletools`, `test_socket`,
  `test_io`, `test_fstring`, `test_compile`, `test_ast`, `test_tokenize`,
  `test_sys_settrace`, `test_faulthandler`, `test_asyncio.test_ssl`, and
  `test_syntax` doctest hints) toward 100% OK and add them to
  `tools/run_cpython_tests.py`.
- Opt-in local tiers in `tools/run_cpython_tests.py`: `--network` runs
  live-network suites (e.g. `test_codecmaps_*`, `test_urllibnet`,
  `test_smtpnet`) and `--bigmem` re-runs `test_bigmem`, `test_largefile`,
  `test_bigaddrspace`, and `test_zipfile64` with `-u largefile,extralargefile`
  (never enabled in CI so CI runners stay offline and within RAM limits).
- Add unit tests for pure-Blood core/module helpers (`Val`, allocator,
  `decimal_core`, `math_special`, `hashlib_core`).

## 2. Performance (next measurement-driven wave)

Continue profiling with `blood profile bpython.main --release --sample
--lines` on `tools/bench.py` workloads and record results in
[doc/experiments.md](experiments.md):

- Focus on the remaining sub-1.0x single-threaded workloads (`fib_rec`
  0.72x, `oop_dispatch` 0.83x; 7-workload compute geomean is currently
  1.01x and `mt_4threads` is 1.48x) and keep `import site` startup ahead
  of CPython (7.99 ms vs 10.46 ms, 1.31x).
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
  `_tkinter`/`idlelib`, `_xxsubinterpreters`, non-Linux platform modules
  (`winreg`, `msvcrt`, `_scproxy`, `vms`), and deprecated-in-3.12 legacy
  modules (`audioop`, `ossaudiodev`, `nis`, `spwd`, `_crypt`). Optional
  GPL-licensed libraries (`_gdbm`, `_dbm`, `readline`) are supported via
  runtime `dlopen` with zero link-time dependency. Pure-Python third-party
  packaging (`venv`, `ensurepip`, `pip` wheel install, `.pyc` generation)
  is supported; live-network and multi-GB bigmem/largefile CPython suites
  are in scope via opt-in local flags (`--network`, `--bigmem`) rather
  than excluded.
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
