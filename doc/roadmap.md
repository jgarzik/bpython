# Roadmap

Remaining work, in priority order. Completed milestones live in git
history and [doc/experiments.md](experiments.md). Each milestone ends
with a fresh-eyes review of `main..updates` and a full dual-arch CI run.

## 1. Conformance burn-down

- Burn down remaining failures in `tools/difftest.py` (currently
  1,281 / 1,403 passing, 91.3%) and the 11 remaining non-OK unmodified
  CPython `Lib/test/` suites (`test_contextlib`, `test_fcntl`,
  `test_functools`, `test_json`, `test_mmap`, `test_module`, `test_patma`,
  `test_positional_only_arg`, `test_sqlite3`, `test_ssl`, `test_typing`;
  136 / 147 curated suites are 100% OK with 11,947 passing cases and 0
  crashes/timeouts).
- Add unit tests for pure-Blood core/module helpers (`Val`, allocator,
  `decimal_core`, `math_special`, `hashlib_core`) and continue expanding
  curated `tools/run_cpython_tests.py` coverage.

## 2. Performance (next measurement-driven wave)

Continue profiling with `blood profile bpython.main --release --sample
--lines` on `tools/bench.py` workloads and record results in
[doc/experiments.md](experiments.md):

- Focus on the remaining sub-1.0x single-threaded workloads (`fib_rec`
  0.61x, `oop_dispatch` 0.92x, `dict_list` 0.98x; 7-workload compute
  geomean is currently 1.00x and `mt_4threads` is 1.66x) and reduce
  `import site` startup latency (8.57 ms vs CPython 9.83 ms).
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
- **`posix` syscalls:** omits `fork`, `forkpty`, `system`, `posix_spawn*`,
  `killpg`, `chroot`, `closerange`, `copy_file_range`/`splice`, and
  xattrs. (`stat`/`lstat`/`fstat`/`utime`/`unlink`/`rename`/`access`/
  `mkfifo`/`mknod` with `dir_fd`, fd `scandir`, `chown`, `statvfs`,
  `uname`, `umask`, `nice`, `times`, `getloadavg`, `ttyname`, `tc*`,
  `sync`, `pathconf`/`sysconf`, `get_terminal_size`, `getgroups`,
  `sched_param`, `openpty`, `pidfd_open`, `eventfd*`, `sendfile`,
  `execv`/`execve`, `register_at_fork`, `resource.prlimit`, `pwd`, `grp`,
  `termios`, `syslog`, and `_locale` are implemented.)
- **`_socket`:** omits `AF_ALG`, `AF_CAN`, `SOCK_RAW`, and `SCM_RIGHTS`
  (`sendmsg`/`recvmsg`); Linux abstract `AF_UNIX` names are supported.
- **`_posixsubprocess`:** runs over `std.sys.spawn_io` rather than raw
  `fork()`; fork-only hooks (`preexec_fn`, `uid`, `gid`, `extra_groups`,
  `umask`) raise `NotImplementedError`, and arbitrary extra `pass_fds`
  beyond stdio are not forwarded.
- **`_signal`:** supports POSIX signal handlers, timers, masks,
  `set_wakeup_fd`, `siginterrupt`, `pthread_sigmask`, `sigpending`,
  `pthread_kill`, `sigwait`, `sigwaitinfo`, `sigtimedwait`, and `pause`;
  `os.fork()` signal-inheritance paths remain omitted.
