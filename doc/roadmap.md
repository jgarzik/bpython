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

Completed in Milestone 5:
- Core runtime hardening (all 16 findings from the 2026-12-24 core review):
  thread-safe `ThreadState` & allocator freelist, `FileIO` locking, `WeakRef`
  race fixes, `unicodedata` (full Unicode 15.1 database with NFC/NFD/NFKC/NFKD
  normalization, `lookup`/`name`, `category`/`bidirectional`/`combining`/
  `east_asian_width`/`mirrored`/`decimal`/`digit`/`numeric`), `_sysconfigdata`
  native module, `sys.stdlib_module_names`, and `_imp._override_frozen_modules_for_tests`.
- Native OS & system-library modules via isolated C11 FFI shims (`src/ffi/`):
  `fcntl` (`fcntl`, `ioctl`, `flock`, `lockf`), `mmap` (anonymous & file-backed
  mappings with PEP 3118 buffer protocol), `_bz2` (`libbz2`), `_lzma`
  (`liblzma`), `pyexpat` (`libexpat` with pthread-coroutine handler bridge,
  unlocking `xml.etree.ElementTree`, `xml.dom.minidom`, `xml.sax`, `plistlib`,
  and `xmlrpc.client`), `_sqlite3` (`libsqlite3` with full DB-API 2.0, UDFs,
  aggregates, window functions, collations, trace/authorizer/progress hooks,
  `Row`, `Blob`, `backup`, `serialize`/`deserialize`, `iterdump`), and `_ssl`
  (OpenSSL 3 `libssl`/`libcrypto` with `_SSLContext`, `_SSLSocket`, `MemoryBIO`,
  `SSLSession`, X.509 verification, ALPN, SNI callback bridge, session reuse,
  unlocking `ssl`, `http.client` HTTPS, and `urllib.request` HTTPS).
- CPython `Lib/test/` conformance harness (`tools/run_cpython_tests.py`)
  running 17 unmodified CPython 3.12 test suites directly against `stdlib/test/`.

Completed in Milestone 6:
- Repository organization: consolidated 51 native stdlib modules from
  `src/pyo/` into `src/modules/`, extracted shared helpers into
  `src/modules/mod_util.blood`, and removed the empty `src/builtins/`
  directory.
- Native pure safe-Blood `_decimal` module (`decimal_core.blood`,
  `decimal_ctx.blood`, `decimal_mod.blood`): full GDA/IEEE 754 decimal
  arithmetic (`Decimal`, `Context`, `SignalDict`, `ContextManager`,
  per-thread `ContextVar` isolation, all 8 rounding modes, transcendental
  ops, format specifiers, and `__doc__`/`__text_signature__`).
- Native interactive REPL (`src/vm/repl.blood`): TTY stdin loop, `-i` and
  `PYTHONINSPECT`, multi-line compound-statement continuation via
  `codeop`-style probing, `sys.ps1`/`sys.ps2`, `sys.displayhook`, `_`
  binding, `KeyboardInterrupt` recovery, and EOF exit.
- Free-threaded crash & race fixes (eliminating all 4 `Fatal Python error`
  failures): fixed duplicate heap-metaclass `decref`/traverse in
  `typenew.blood`, locked `type_lookup` in `typeobj.blood`, guarded
  concurrent `list.sort()` (`OBF_SORT_DIRTY`), locked `array.array`,
  `bytearray`, `__slots__` member descriptors, and closure `OP_*_DEREF`
  accesses, and removed duplicate heap-type `decref` in `module_dealloc`.
- Native `_queue` (`SimpleQueue`, `Empty`; 54/54 CPython `test_queue`),
  `resource` (`getrlimit`, `setrlimit`, `getrusage`, `getpagesize`,
  `struct_rusage`), POSIX `chdir`/`fchdir`/`putenv`/`unsetenv`, and
  `_signal` `setitimer`/`getitimer`/`alarm`/`siginterrupt`/
  `set_wakeup_fd` with async-signal-safe `SIGALRM` delivery and
  `SA_RESTART`/EINTR handling.
- Conformance burn-down past 1,000 differential tests (**1,005 / 1,404**,
  +103 over Milestone 5, 0 regressions): `aiter`/`anext`,
  `FunctionType.__new__`, `TracebackType.__new__`, `code.co_lnotab`/
  `_varname_from_oparg`, `sys.{get,set}_int_max_str_digits`/
  `_getframemodulename`, `gc.get_stats()`, CPython `Py_TPFLAGS_*`,
  `object.__reduce_ex__` protocol >= 2, `member_descriptor`s for
  `complex.{real,imag}` and `function.__globals__`, auto `__hash__=None`
  on `__eq__` override, untracked empty/atomic dicts, `sys.settrace()`
  line/resume parity, `sys.unraisablehook` object/msg parity, PEP 695
  `type.__type_params__`/reserved `__classdict__`/`nonlocal` checks, and
  CLI `--help-*`/`--check-hash-based-pycs`/directory/zipapp execution.

Remaining (Milestone 7+):
- Conformance burn-down across CPython's `Lib/test/` suite (including
  remaining failures in `test_sqlite3`, `test_pyexpat`, `test_zlib`,
  `test_mmap`, `test_json`, `test_decimal`, and `test_ssl`).

## 2. Final work

- Remaining modules and documented divergences.
- Performance on x86-64: inline caches, superinstructions, measured
  against CPython.
- AArch64 gate under QEMU.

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
  - Working directory & env mutation: `chroot`, `umask` (`chdir`,
    `fchdir`, `putenv`, and `unsetenv` are implemented via `fcntl_shim.c`).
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
  `std.sys.SignalWatcher` (`signalfd` on Linux) for Blood's 6 watched
  signals (`SIGINT`, `SIGTERM`, `SIGHUP`, `SIGQUIT`, `SIGUSR1`,
  `SIGUSR2`), plus async-signal-safe shim delivery for timers and
  interrupts (`alarm`, `setitimer`, `getitimer`, `siginterrupt`,
  `set_wakeup_fd`); low-level mask/wait syscalls (`pthread_sigmask`,
  `sigpending`, `sigwait`, `sigwaitinfo`, `sigtimedwait`, `pause`) remain
  omitted.
