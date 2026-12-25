# Roadmap

Remaining work, in priority order. Completed milestones live in git
history and [doc/experiments.md](doc/experiments.md). Each milestone ends
with a fresh-eyes review of `main..updates` and a full dual-arch CI run.

## 1. Library and module upgrades

- **Streaming `zlib` over `libz` shim (`D3`):** replace the current
  non-streaming `std.compress.deflate` wrapper with an isolated C11 shim
  (`src/ffi/zlib_shim.c`, matching `bz2_shim.c` and `lzma_shim.c`) so
  `compressobj().compress()`, `Z_SYNC_FLUSH`, and incremental
  `decompressobj` match CPython `Lib/test/test_zlib` (72/72).
- **OpenSSL `libcrypto` digests in `_hashlib`:** back standard digests
  (MD5, SHA-1/2/3, BLAKE2, HMAC, PBKDF2, scrypt) with already-linked
  OpenSSL `libcrypto` instead of unaudited pure-Blood implementations.

## 2. Performance (measurement-driven)

Profile the release binary with `blood profile` (`--lines`, `--static`,
`--alloc`, `--against`) on `tools/bench.py` workloads and record results
in [doc/experiments.md](doc/experiments.md) before optimizing. Priority
hypotheses to test:

- Method and attribute inline caches (avoiding MRO dict probes and locks
  on every `LOAD_ATTR`).
- Frame allocation reuse and fast call path for recursive Python calls
  (`fib_rec`, `oop_dispatch`).
- Dense native id ordering by signature class (`tools/gen.py`) for jump
  table codegen.
- Immediate fast paths for `FOR_ITER` (range/list) and integer ops.
- Release build flags (`--lto thin`, `--opt 3`, PGO) once profiled.

## 3. Conformance burn-down

- Burn down remaining failures in `tools/difftest.py` (currently
  1,007 / 1,405 passing) and unmodified CPython `Lib/test/` suites
  (`test_sqlite3`, `test_pyexpat`, `test_zlib`, `test_mmap`, `test_json`,
  `test_decimal`, `test_ssl`, `test_pickle`, `test_subprocess`,
  `test_datetime`).
- Add unit tests for pure-Blood core/module helpers (`Val`, allocator,
  `decimal_core`, `math_special`, `hashlib_core`) and commit a baseline
  for `tools/run_cpython_tests.py` in CI.

## 4. Code generation and structural cleanup

- `@layout` annotation in `tools/gen.py` to generate field offsets,
  `type_spec`, `tp_traverse`/`tp_clear`/`tp_dealloc`, and member getters.
- `@forward` native and slot-table generation (`weakref.blood`,
  `typeslots.blood`) and unified AST node table generation (`pyast.blood`).
- Hoist shared module helpers into `src/modules/mod_util.blood`, split
  oversized functions (`sre_match_inner`, `upk_load_impl`, `visit_stmt`,
  `compile_expr`), and replace closed integer code families with enums.
- Unify duplicated `str`/`bytes` search and method logic.

## 5. Blood v0.0.23+ toolchain follow-up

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
  `posix_spawn*`, `killpg`, `nice`, `get/setpriority`, `sched_*`, `times`,
  `getloadavg`, `register_at_fork`, uid/gid/pgid/sid setters, `chroot`,
  `umask`, `lseek`, `dup`/`dup2`, `closerange`, `ttyname`, `tc*`,
  `openpty`, `sendfile`/`copy_file_range`/`splice`, `*at` directory-fd
  ops, `chown`/`mkfifo`/`mknod`/`statvfs`/`sync`, `pathconf`/`sysconf`,
  `uname`, `get_terminal_size`, and xattrs. `std.sys.Stat` reports `0` for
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
  `SIGHUP`, `SIGQUIT`, `SIGUSR1`, `SIGUSR2`) plus async-signal-safe timers
  and interrupts (`alarm`, `setitimer`, `getitimer`, `siginterrupt`,
  `set_wakeup_fd`); low-level mask/wait syscalls (`pthread_sigmask`,
  `sigpending`, `sigwait*`, `pause`) remain omitted.
