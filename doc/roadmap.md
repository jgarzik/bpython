# Roadmap

Remaining work, in order. Each milestone ends with a fresh-eyes review of
its diff and a full test run before the next begins.

## 1. Runtime & stdlib completion

Completed in Milestones 1-3:
- Free-threaded runtime foundations (single-word atomic `OB_REF`, per-slot
  object locks, stop-the-world GC, thread-exit allocator cache flushing)
  and native `_thread` over real OS threads (`std.tasks.PoolTasks`).
- Source compiler (`src/comp/`): full Python 3.12 tokenizer (PEP 263,
  PEP 701 f-strings), parser, native `_ast` & `_tokenize`, symtable
  (PEP 709, PEP 695), bytecode/linetable/exctable emitter,
  `compile()`/`eval()`/`exec()`, direct `.py` execution, and standard CLI
  flags (`-c`, `-m`, `-V`, `-B`, `-O`, `-u`, `-W`, `-`).
- Core protocols & VM features: PEP 3118/688 buffer protocol and full N-D
  strided `memoryview`, `async_generator` (`__aiter__`/`__anext__`/
  `asend`/`athrow`/`aclose`), `code.co_lines()`/`co_positions()`/
  `replace()`, `bytes`/`bytearray` `%` formatting, pattern matching
  (`MATCH_KEYS`/`MATCH_CLASS`), `sys.settrace`/`setprofile` with writable
  `f_trace`/`f_trace_lines`/`f_trace_opcodes`, `sys.excepthook`/
  `unraisablehook`/`audit`/`getallocatedblocks`/`get_asyncgen_hooks`/
  `hash_info`.
- Native modules: `_io`, `posix`, `math`, `cmath`, `time`, `errno`,
  `_abc`, `_codecs`, `_ast`, `_tokenize`, `_collections`, `_functools`,
  `_operator`, `_typing`, `_string`, `itertools`, `gc`, `weakref`, `_sre`,
  `_struct`, `array`, `_imp`, `marshal`, `_warnings`, `_contextvars`,
  `_stat`, `_signal`, `atexit`.

Remaining (Milestone 4+):
- Next high-leverage native modules within what `std.sys` / Blood stdlib
  exposes: `_random` (unblocks `random`, `tempfile`, `statistics`),
  `_json`, `binascii`, `zlib` (`std.compress`), `_hashlib`/`_sha256`/
  `_md5`/`_blake2` (`std.crypto`), `_datetime`, `_bisect`, `_heapq`,
  `_pickle`, `_csv`, `_socket`/`_ssl`, `select`/`fcntl`.
- Import: finders on `sys.meta_path` and `sys.path_hooks`, loaders in
  `__loader__` and `__spec__.loader`, `importlib` bootstrap integration,
  hash-checked `.pyc` files.
- Rewire `sys.stdin`, `sys.stdout`, and `sys.stderr` from `stdprinter` to
  `_io.TextIOWrapper` after startup.
- CPython's own `Lib/test/` suite as the conformance gate.

## 2. Final work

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
- `_signal` safe-Blood limits: external OS signal delivery uses
  `std.sys.SignalWatcher` (`signalfd` on Linux), which watches Blood's 6
  supported signals (`SIGINT`, `SIGTERM`, `SIGHUP`, `SIGQUIT`, `SIGUSR1`,
  `SIGUSR2`); process timers and low-level mask/wakeup syscalls (`alarm`,
  `setitimer`, `getitimer`, `pthread_sigmask`, `sigpending`, `sigwait`,
  `sigwaitinfo`, `sigtimedwait`, `siginterrupt`, `pause`,
  `set_wakeup_fd`) are omitted because `std.sys.Signals` does not expose
  them.
