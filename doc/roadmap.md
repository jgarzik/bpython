# Roadmap

Remaining work, in priority order. Completed milestones live in git
history and [doc/experiments.md](experiments.md). Each milestone ends
with a fresh-eyes review of `main..updates` and a full dual-arch CI run.

## 1. Conformance burn-down

- Burn down remaining failures in `tools/difftest.py` (currently
  1,066 / 1,404 passing, 75.9%) and unmodified CPython `Lib/test/` suites
  (`test_sqlite3`, `test_pyexpat`, `test_mmap`, `test_json`, `test_csv`,
  `test_binascii`, `test_heapq`, `test_ssl`, `test_decimal`, `test_pickle`,
  `test_subprocess`, `test_datetime`).
- Add unit tests for pure-Blood core/module helpers (`Val`, allocator,
  `decimal_core`, `math_special`, `hashlib_core`) and commit a baseline
  for `tools/run_cpython_tests.py` in CI.

## 2. Performance (next measurement-driven wave)

Continue profiling with `blood profile bpython.main --release --sample
--lines` on `tools/bench.py` workloads and record results in
[doc/experiments.md](experiments.md):

- Specialize arithmetic/comparison fast paths (`BINARY_OP` float/int,
  `fib_rec`, `float_math`, `gen_itertools`).
- Investigate multi-threaded lock contention on `PySimpleQueue` and
  evaluate release build flags (`--lto thin`, `--opt 3`, PGO).

## 3. Code generation and structural cleanup

- `@layout` annotation in `tools/gen.py` to generate field offsets,
  `type_spec`, `tp_traverse`/`tp_clear`/`tp_dealloc`, and member getters.
- `@forward` native and slot-table generation (`weakref.blood`,
  `typeslots.blood`) and unified AST node table generation (`pyast.blood`).
- Hoist shared module helpers into `src/modules/mod_util.blood`, split
  oversized functions (`sre_match_inner`, `upk_load_impl`, `visit_stmt`,
  `compile_expr`), and replace closed integer code families with enums.
- Unify duplicated `str`/`bytes` search and method logic.

## 4. Blood v0.0.23+ toolchain follow-up

Hold at Blood `0.0.20` (`package.blood`) until `v0.0.23` is tagged (skipping
`v0.0.21`/`v0.0.22` due to the `TriOuterTrim` miscompile). Once `v0.0.23`
ships:

- Run the toolchain trial recipe, bump `package.blood`, and update CI
  caching for `~/.cache/blood/v1/ws/`.
- Run `blood rewrite --pass explicit-visibility` (or scripted sweep) for
  explicit `pub`/`priv` before bare visibility flips to private.
- Evaluate `std.sys.Thread` as an alternative to `PoolTasks` for `_thread`
  and enable `blood test --release --tsan` in CI.

## Known platform and stdlib limits

- **Allocator page return:** freed blocks recycle across threads via
  `G_GLOBAL_FREE` and `G_BUMP_FREE`, but committed pages are not unmapped
  back to the OS.
- **`posix` syscalls:** omits `fork`, `forkpty`, `exec*`, `system`,
  `posix_spawn*`, `killpg`, `nice`, `times`, `getloadavg`,
  `register_at_fork`, uid/gid/pgid/sid setters, `chroot`, `umask`,
  `closerange`, `ttyname`, `tc*`, `openpty`,
  `sendfile`/`copy_file_range`/`splice`, `*at` directory-fd ops,
  `chown`/`mknod`/`statvfs`/`sync`, `pathconf`/`sysconf`, `uname`,
  `get_terminal_size`, and xattrs. `std.sys.Stat` reports `0` for
  `st_uid`/`st_gid`, `2`/`1` for `st_nlink`, and falls back to `mtime` for
  `st_atime`.
- **`_socket`:** omits Linux abstract `AF_UNIX` names, `AF_ALG`, `AF_CAN`,
  `SOCK_RAW`, and `SCM_RIGHTS` (`sendmsg`/`recvmsg`).
- **`_posixsubprocess`:** runs over `std.sys.spawn_io` rather than raw
  `fork()`; fork-only hooks (`preexec_fn`, `uid`, `gid`, `extra_groups`,
  `umask`) raise `NotImplementedError`, and arbitrary extra `pass_fds`
  beyond stdio are not forwarded.
- **`time`:** `process_time*` and `thread_time*` fall back to the monotonic
  clock; `tzset()` does not reload mutated `TZ`.
- **`_signal`:** watches Blood's 6 OS signals (`SIGINT`, `SIGTERM`,
  `SIGHUP`, `SIGQUIT`, `SIGUSR1`, `SIGUSR2`) plus async-signal-safe timers,
  interrupts, and signal masks (`alarm`, `setitimer`, `getitimer`,
  `siginterrupt`, `set_wakeup_fd`, `pthread_sigmask`, `sigpending`);
  blocking wait syscalls (`sigwait*`, `pthread_kill`, `pause`) remain
  omitted.
