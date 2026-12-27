# bpython

[![CI](https://github.com/jgarzik/bpython/actions/workflows/ci.yml/badge.svg)](https://github.com/jgarzik/bpython/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

A free-threaded Python 3.12 interpreter written in safe
[Blood](https://blood-lang.org) (with isolated C11 FFI shims in `src/ffi/`
for direct-linked permissive system libraries — OpenSSL, SQLite, Expat,
libz, libbz2, liblzma, ncursesw/panelw — plus runtime `dlopen` shims for
optional `libgdbm`, `libgdbm_compat`, and `libreadline`/`libedit`), ported
from [apython](https://github.com/jgarzik/apython).

bpython compiles and executes `.py` source files and CPython 3.12 `.pyc`
bytecode directly, provides a native interactive REPL, runs CPython's
unmodified `stdlib/` modules across multiple OS threads with no GIL,
bootstraps CPython's own `importlib._bootstrap` and `site`, and passes
**1,316 / 1,406** differential tests against CPython 3.12 (**93.6%**, 0
regressions; **755 / 755** non-test stdlib `.py` modules compile under
bpython's own compiler; **18,706** passing cases across **197** unmodified
CPython `Lib/test/` suites via `tools/run_cpython_tests.py`, with
**193 / 197** suites at 100% OK and 0 crashes/timeouts, including
`test_argparse`, `test_collections`, `test_concurrent_futures`,
`test_contextlib`, `test_dataclasses`, `test_dbm`, `test_dbm_gnu`,
`test_dbm_ndbm`, `test_email`, `test_enum`, `test_fcntl`, `test_fork1`,
`test_ftplib`, `test_functools`, `test_gc`, `test_httplib`, `test_imaplib`,
`test_itertools`, `test_json`, `test_mailbox`, `test_mmap`,
`test_multiprocessing_fork`, `test_multiprocessing_forkserver`,
`test_multiprocessing_spawn`, `test_opcodes`, `test_pathlib`, `test_patma`,
`test_pyexpat`, `test_queue`, `test_re`, `test_readline`, `test_sax`,
`test_sched`, `test_shelve`, `test_signal`, `test_statistics`,
`test_struct`, `test_tempfile`, `test_thread`, `test_threading_local`,
`test_threadsignals`, `test_typing`, `test_unicodedata`, `test_unittest`,
`test_urllib`, `test_xml_etree`, `test_zipfile`, and `test_zlib`).
See [doc/roadmap.md](doc/roadmap.md) for remaining work and platform limits.

## Conformance and benchmarks

Measured on Linux x86-64 (24 CPUs, Blood `0.0.25` pinned in
`package.blood`, release build, Python 3.12.3, median of 7 interleaved runs
via `python3.12 tools/bench.py --rounds 7`; `>1.0x` means bpython is
faster). See [doc/experiments.md](doc/experiments.md) for full methodology
and history.

### Conformance summary

| Suite | Result |
|-------|--------|
| Blood lint (`blood lint`) | **0 warnings** (gated in CI) |
| Blood unit tests (`blood test`) | **449 / 449** passed |
| Stdlib source compile (`tools/check_stdlib_compile.py`) | **755 / 755** `.py` files |
| Differential suite (`tools/difftest.py`) | **1,316 / 1,406** passed (93.6%, 0 regressions) |
| CPython `Lib/test/` (`tools/run_cpython_tests.py`) | **18,706** passing cases across **197** suites (**193 / 197** 100% OK, 0 crashes/timeouts) |

### Performance vs CPython 3.12

End-to-end subprocess timings including full `import site` startup on both
interpreters:

| Workload | bpython | CPython 3.12 | Speedup |
|----------|---------|--------------|---------|
| `startup_py` (direct `.py`, full `importlib` + `site` + `TextIOWrapper`) | 8.76 ms | 9.59 ms | **1.09x** |
| `startup_pyc` (`.pyc`) | 9.02 ms | 12.65 ms | **1.40x** |
| `compile_100fn` (compile + run 100 funcs) | 8.68 ms | 10.68 ms | **1.23x** |
| `mt_4threads` (4 pure-Python OS threads, 300k iters/thread) | 21.24 ms | 31.29 ms | **1.47x** |
| `dict_list` (50k dict/list comprehension) | 14.94 ms | 14.32 ms | 0.96x |
| `str_fmt` (25k f-string formatting) | 14.21 ms | 13.27 ms | 0.93x |
| `gen_itertools` (200k generator + `islice`) | 13.36 ms | 17.30 ms | **1.29x** |
| `int_loop` (1M integer loop) | 27.21 ms | 39.09 ms | **1.44x** |
| `oop_dispatch` (150k method calls) | 18.07 ms | 15.40 ms | 0.85x |
| `float_math` (150k `sin` + `sqrt`) | 17.85 ms | 20.60 ms | **1.15x** |
| `fib_rec` (`fib(26)` recursive) | 24.06 ms | 15.56 ms | 0.65x |
| **7-workload single-threaded compute geomean** | — | — | **1.01x** |

## Goals

- Conformance with CPython 3.12.x, judged by CPython's own test suite.
- Core VM, compiler, allocator, and GC written in safe Blood with no
  `std.Unsafe`; thin isolated C11 FFI shims under `src/ffi/` split into
  direct-linked permissive libraries (`libssl`/`libcrypto`, `libsqlite3`,
  `libexpat`, `libz`, `libbz2`, `liblzma`, `libncursesw`/`libpanelw`,
  `libm`, CJK codec tables), runtime-`dlopen` optional libraries
  (`libgdbm`, `libgdbm_compat`, `libreadline`/`libedit` with zero
  link-time GPL dependency), and OS syscalls (`fcntl`, `mmap`, `resource`,
  `posix`, `_posixsubprocess`, `pwd`/`grp`, `termios`, `syslog`, `locale`,
  `signal`, `time`, `_posixshmem`, `_multiprocessing`, `AF_UNIX`/`SCM_RIGHTS`
  sockets).
- Free-threaded: bytecode runs in parallel on several cores, with no GIL.
- Fast on Linux x86-64 and correct on Linux AArch64.
- Run CPython's standard library unmodified.

## Non-goals

- The CPython C API and arbitrary third-party CPython C extension modules.
- `ctypes`.
- Matching CPython's object layout or internal bytecode offsets.

## Quick start

Install the Blood toolchain pinned in `package.blood` (`blood toolchain
install 0.0.25`), then:

```sh
blood build --release -o bpython          # build ./bpython
./bpython script.py                       # compile and run .py directly
./bpython -c "import re; print(re.findall(r'\w+', 'hello bpython'))"
./bpython -m unittest ...                 # run stdlib modules with -m
python3.12 tools/bench.py --rounds 5      # reproduce benchmark table
```

Regenerate and verify tables under `src/gen/` after adding a native
function, static type, or static name:

```sh
python3.12 tools/gen.py                   # rewrite src/gen/
python3.12 tools/gen.py --check           # fail if src/gen/ is stale
blood check && blood lint && blood test   # check, lint, and unit-test
```

## Documentation

| Document | Contents |
|----------|----------|
| [DESIGN.md](DESIGN.md) | Architecture, invariants, and trade-offs |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Build, test, code style, and PR guide |
| [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) | Community standards |
| [.github/SECURITY.md](.github/SECURITY.md) | Security reporting policy |
| [doc/blood-notes.md](doc/blood-notes.md) | Blood idioms, tooling, and limits |
| [doc/roadmap.md](doc/roadmap.md) | Remaining work and platform limits |
| [doc/experiments.md](doc/experiments.md) | Measurements behind design choices |
