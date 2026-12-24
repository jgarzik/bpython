# Roadmap

Remaining work, in order. Each milestone ends with a fresh-eyes review of
its diff and a full test run before the next begins.

## 1. Runtime & stdlib completion

- Remaining native modules blocking stdlib imports: `_thread`, `_codecs`,
  `_sre`, `_abc`, `errno`, `_stat`, `_json`, `_struct`, `binascii`,
  `zlib`, `_hashlib`, and the remaining CPython C extensions within what
  `std.sys` exposes.
- Remaining bytecodes and core objects: `memoryview` / buffer protocol,
  `MATCH_KEYS` / `MATCH_CLASS` pattern opcodes, `builtins.dir`,
  `async_gen_wrap`, `sys.displayhook`.
- Import: finders on `sys.meta_path` and `sys.path_hooks`, loaders in
  `__loader__` and `__spec__.loader`, `importlib` from the vendored
  `Lib/`, hash-checked compiled files.
- Rewire `sys.stdin`, `sys.stdout`, and `sys.stderr` from `stdprinter` to
  `_io.TextIOWrapper` after startup.
- Threads: the shared half of biased reference counting (merge queue),
  object locks, stop-the-world, thread-exit cache flushing.
- CPython's own test suite as the conformance gate.

## 2. Source compiler

Tokenizer, parser, symbol table, code generator, and assembler in Blood,
so `./bpython script.py`, `compile()`, `eval()`, and `exec()` need no
CPython.

## 3. Final work

- Remaining modules and documented divergences.
- Performance on x86-64: inline caches, superinstructions, measured
  against CPython.
- AArch64 gate under QEMU.
- Interactive session.

## Known limits to resolve

- The allocator never returns memory to the OS and loses a thread's cache
  when the thread exits.
- `posix` omits OS syscalls unavailable in safe Blood (`std.sys`) so
  `os.py` capability checks succeed:
  - Process lifecycle & IPC: `fork`, `forkpty`, `exec*`, `wait*`,
    `system`, `posix_spawn*`, `killpg`, `abort`, `nice`,
    `get/setpriority`, `sched_*`, `times`, `getloadavg`,
    `register_at_fork`.
  - Identity & credentials: `getppid`, `get/setuid`, `get/setgid`,
    `seteuid`/`setegid` setters, `get/setgroups`, `get/setpgrp`,
    `get/setpgid`, `get/setsid`, `getlogin`, `ctermid`.
  - Working directory & env mutation: `chdir`, `fchdir`, `chroot`,
    `umask`, `putenv`, `unsetenv`.
  - FD duplication, seeking, pipes & flags: `lseek`, `dup`, `dup2`,
    `pipe`, `pipe2`, `closerange`, `get/set_inheritable`,
    `get/set_blocking`, `device_encoding`, `ttyname`, `tc*`, `openpty`,
    `sendfile`, `copy_file_range`, `splice`, `readv`/`writev`,
    `preadv`/`pwritev`, `posix_fadvise`/`fallocate`, `lockf`,
    `memfd_create`, `eventfd`, `pidfd_open`.
  - Directory-fd (`*at`) ops, `chown`/`lchown`/`fchown`, `mkfifo`,
    `mknod`, `statvfs`, `sync`, `pathconf`/`sysconf`/`confstr`, `uname`,
    `get_terminal_size`, extended attributes.
  - `std.sys.Stat` does not expose `uid`, `gid`, `nlink`, or separate
    `atime` (`st_uid`/`st_gid` report `0`, `st_nlink` reports `2` for
    directories and `1` otherwise, `st_atime` falls back to `modified`).
- `time` safe-Blood limits: `process_time*` and `thread_time*` fall back
  to the monotonic clock (`CLOCK_PROCESS_CPUTIME_ID` /
  `CLOCK_THREAD_CPUTIME_ID` and `clock_gettime(clk_id)` are not exposed
  by public `std.sys.Clock`); `tzset()` does not dynamically reload
  mutated `TZ`.
