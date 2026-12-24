# Roadmap

Remaining work, in order. Each milestone ends with a fresh-eyes review of
its diff and a full test run before the next begins.

## 1. Runtime & stdlib completion

Completed in Milestones 1 & 2:
- Free-threaded runtime foundations (single-word atomic `OB_REF`, per-slot
  object locks, stop-the-world GC, thread-exit allocator cache flushing)
  and native `_thread` over real OS threads (`std.tasks.PoolTasks`).
- Core stdlib & native modules: `_io`, `posix`, `math`, `time`, `errno`,
  `_abc`, `_codecs`, `_ast`, `_collections`, `_functools`, `_operator`,
  `_typing`, `_string`, `itertools`, `gc`, `weakref`.
- Pattern matching opcodes (`MATCH_KEYS`, `MATCH_CLASS`), `builtins.dir`
  and `__dir__`, `sys.displayhook`, `sys.float_info`/`flags`, and
  `object.__reduce_ex__`.

Remaining (Milestone 3+):
- High-leverage native modules blocking stdlib imports & tests: `_sre`
  (289 tests + `re`/`warnings`/`typing`/`string`/`json`/`pathlib`/
  `dataclasses`), `_struct` (38), `array` (37), `_signal` (18), `_imp`
  (13), `marshal` (10), `_contextvars` (8), `cmath` (7), `_stat`, `_json`,
  `binascii`, `zlib`, `_hashlib`, and remaining CPython C extensions
  within what `std.sys` exposes.
- Remaining core objects & protocols: `memoryview` / buffer protocol,
  `async_gen_wrap`.
- Import: finders on `sys.meta_path` and `sys.path_hooks`, loaders in
  `__loader__` and `__spec__.loader`, `importlib` from the vendored
  `Lib/`, hash-checked compiled files.
- Rewire `sys.stdin`, `sys.stdout`, and `sys.stderr` from `stdprinter` to
  `_io.TextIOWrapper` after startup.
- CPython's own test suite as the conformance gate.

## 2. Source compiler (completed in Milestone 2)

Full Python 3.12 tokenizer (PEP 263, PEP 701 f-strings), parser, native
`_ast` module & bidirectional bridge, symtable (PEP 709 inlined
comprehensions, PEP 695 generics), bytecode/linetable/exctable emitter,
`compile()`/`eval()`/`exec()`, direct `.py` execution and import, and
standard CLI flags (`-c`, `-m`, `-V`, `-B`, `-O`, `-u`, `-W`, `-`).

## 3. Final work

- Remaining modules and documented divergences.
- Performance on x86-64: inline caches, superinstructions, measured
  against CPython.
- AArch64 gate under QEMU.
- Interactive session (REPL).

## Known limits to resolve

- The allocator never returns committed pages to the OS (thread-exit
  cache flushing to the global freelist is implemented).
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
