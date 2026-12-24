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

Completed in Milestone 4:
- Pure-compute & data native modules: `_random` (exact MT19937),
  `_bisect`, `_heapq`, `binascii`, `zlib` (over `std.compress.deflate`),
  `_hashlib`/`_md5`/`_sha1`/`_sha2`/`_sha3`/`_blake2` (over `std.crypto`
  plus pure safe-Blood MD5, SHA-224, RFC 7693 BLAKE2b/s, HMAC, PBKDF2,
  scrypt), `_json`, `_csv`, `_datetime`, and `_pickle` (protocols 0-5,
  framing, `PickleBuffer`).
- Stdio rewire: `sys.stdin`, `sys.stdout`, `sys.stderr` (and `__*__`)
  rewired at startup to `_io.TextIOWrapper(BufferedReader/Writer(FileIO))`
  with `-u`/`PYTHONUNBUFFERED`, `PYTHONIOENCODING`, `PYTHONOPTIMIZE`,
  `backslashreplace` on stderr, and closed-fd `None` fallback.
- OS/networking & subprocess modules: `select` (`select`, `poll`, `epoll`
  over `std.sys.Poll`), `_socket` (`AF_INET`, `AF_INET6`, `AF_UNIX`,
  `SOCK_STREAM`, `SOCK_DGRAM`, `socketpair`, DNS, `if_nameindex` over
  `std.sys.Net`/`Unix`/`Dns`/`Poll`), `posix.pipe`/`pipe2`/`waitpid`/
  `WIF*`/`get_inheritable`/`set_inheritable`, `sys.executable`, and
  `_posixsubprocess.fork_exec` (over `std.sys.spawn_io` + `PoolTasks`
  pump supervisor, unlocking `subprocess` and the full `asyncio` stack).
- Full CPython `importlib._bootstrap` and `_bootstrap_external` execution
  at startup (`_frozen_importlib`, `_frozen_importlib_external`,
  `sys.meta_path`, `sys.path_hooks`, `ModuleSpec`, `_module_repr`).

Remaining (Milestone 5+):
- Remaining stdlib native modules: `_ssl` (over `std.tls`), `unicodedata`,
  `fcntl`, `mmap`, `zlib`/`_bz2`/`_lzma`, `_sqlite3`, `_decimal`,
  `_sysconfigdata` shim.
- CPython's own `Lib/test/` suite as the primary conformance gate.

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
  - Process lifecycle & IPC: `fork`, `forkpty`, `exec*`, `system`,
    `posix_spawn*`, `killpg`, `abort`, `nice`, `get/setpriority`,
    `sched_*`, `times`, `getloadavg`, `register_at_fork`.
  - Identity & credentials: `getppid`, `get/setuid`, `get/setgid`,
    `seteuid`/`setegid` setters, `get/setgroups`, `get/setpgrp`,
    `get/setpgid`, `get/setsid`, `getlogin`, `ctermid`.
  - Working directory & env mutation: `chdir`, `fchdir`, `chroot`,
    `umask`, `putenv`, `unsetenv`.
  - FD duplication, seeking & flags: `lseek`, `dup`, `dup2`, `closerange`,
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
- `_socket` safe-Blood limits: Linux abstract `AF_UNIX` namespace names
  (`\x00...` / autobind `b""`), `AF_ALG`, `AF_CAN`, raw sockets
  (`SOCK_RAW`), and ancillary SCM_RIGHTS fd-passing (`sendmsg`/`recvmsg`)
  are not exposed by `std.sys.Net`/`std.sys.Unix`.
- `_posixsubprocess` safe-Blood limits: implemented over
  `std.sys.spawn_io` (`IoChild`) and pipe-pump tasks rather than raw
  `fork()`. Fork-only options (`preexec_fn`, `uid`, `gid`,
  `extra_groups`, `umask`) are rejected with `NotImplementedError`; extra
  arbitrary `pass_fds` beyond stdin/stdout/stderr are not forwarded.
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
