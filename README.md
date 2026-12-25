# bpython

[![CI](https://github.com/jgarzik/bpython/actions/workflows/ci.yml/badge.svg)](https://github.com/jgarzik/bpython/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

A free-threaded Python 3.12 interpreter written in safe
[Blood](https://blood-lang.org) (with thin C11 FFI shims in `src/ffi/` for
system C libraries: OpenSSL, SQLite, Expat, libbz2, and liblzma), ported from
[apython](https://github.com/jgarzik/apython).

bpython compiles and executes `.py` source files and CPython 3.12 `.pyc`
bytecode directly, runs CPython's unmodified `stdlib/` modules across
multiple OS threads with no GIL, bootstraps CPython's own
`importlib._bootstrap`, and passes **902 / 1403** differential tests
against CPython 3.12 (0 regressions; **111 / 111** probed stdlib modules
cold-import cleanly; **1,035** passing cases across unmodified CPython
`Lib/test/` suites via `tools/run_cpython_tests.py`). See
[doc/roadmap.md](doc/roadmap.md) for remaining milestones and documented
limits.

## Conformance & Benchmarks

Measured on Linux x86-64 (Blood 0.0.20, release build, median of 5 runs
against `/usr/bin/python3.12`; `>1.0x` means bpython is faster). See
[doc/experiments.md](doc/experiments.md) for full methodology and history.

### Conformance summary

| Suite | Result |
|-------|--------|
| Blood unit tests (`blood test`) | **452 / 452** passed |
| Differential suite (`tools/difftest.py`) | **902 / 1403** passed (64.3%, 0 regressions) |
| Extended stdlib cold-import probe | **111 / 111** modules (100%) |
| CPython `Lib/test/test_lzma` (`-m unittest`) | **120 / 120** passed (1 skipped) |
| CPython `Lib/test/test_bz2` (`-m unittest`) | **100 / 100** passed (1 skipped) |
| CPython `Lib/test/test_random` (`-m unittest`) | **98 / 98** passed (3 skipped) |
| CPython `Lib/test/test_bisect` (`-m unittest`) | **46 / 46** passed (0 skipped) |
| CPython `Lib/test/test_unicodedata` (`-m unittest`) | **28 / 28** passed (1 skipped) |
| CPython `Lib/test/test_select` (`-m unittest`) | **5 / 5** passed (1 skipped) |
| CPython `Lib/test/test_xml_etree` (`-m unittest`) | **193 / 195** non-skipped passed (5 skipped) |
| CPython `Lib/test/test_csv` (`-m unittest`) | **118 / 120** non-skipped passed (6 skipped) |
| CPython `Lib/test/test_binascii` (`-m unittest`) | **68 / 72** non-skipped passed (1 skipped) |
| CPython `Lib/test/test_zlib` (`-m unittest`) | **60 / 72** non-skipped passed (4 skipped) |
| CPython `Lib/test/test_pyexpat` (`-m unittest`) | **39 / 44** non-skipped passed (1 skipped) |
| CPython `Lib/test/test_sqlite3` (`-m unittest`) | **76** passed (2 skipped, 9 fail, 20 err) |
| CPython `Lib/test/test_mmap` (`-m unittest`) | **32 / 38** non-skipped passed (8 skipped) |

### Performance vs CPython 3.12

| Workload | bpython | CPython 3.12 | Speedup |
|----------|---------|--------------|---------|
| `startup_py` (direct `.py`, full `importlib` + `TextIOWrapper`) | 4.19 ms | 8.76 ms | **2.09x** |
| `startup_pyc` (`.pyc`) | 4.08 ms | 8.92 ms | **2.19x** |
| `compile_100fn` (compile + run 100 funcs) | 4.55 ms | 9.32 ms | **2.05x** |
| `mt_4threads` (4 pure-Python OS threads, 300k iters/thread) | 36.09 ms | 38.71 ms | **1.07x** |
| `dict_list` (50k dict/list comprehension) | 10.25 ms | 14.32 ms | **1.40x** |
| `str_fmt` (25k f-string formatting) | 11.38 ms | 13.51 ms | **1.19x** |
| `gen_itertools` (200k generator + `islice`) | 11.65 ms | 12.46 ms | **1.07x** |
| `int_loop` (1M integer loop) | 51.41 ms | 38.53 ms | 0.75x |
| `oop_dispatch` (150k method calls) | 26.50 ms | 16.97 ms | 0.64x |
| `float_math` (150k `sin` + `sqrt`) | 32.82 ms | 19.22 ms | 0.59x |
| `fib_rec` (`fib(26)` recursive) | 31.93 ms | 14.87 ms | 0.47x |
| **7-workload single-threaded compute geomean** | — | — | **0.81x** |

## Goals

- Conformance with CPython 3.12.x, judged by CPython's own test suite.
- Core VM, compiler, allocator, and GC written in safe Blood with no
  `std.Unsafe`; thin isolated C11 FFI shims under `src/ffi/` only where
  stdlib modules wrap system C libraries (`libssl`/`libcrypto`,
  `libsqlite3`, `libexpat`, `libbz2`, `liblzma`) or OS syscalls (`fcntl`,
  `mmap`).
- Free-threaded: bytecode runs in parallel on several cores, with no GIL.
- Fast on Linux x86-64 and correct on Linux AArch64.
- Run CPython's standard library unmodified.

## Non-goals

- The CPython C API and arbitrary third-party CPython C extension modules.
- `ctypes`.
- Matching CPython's object layout or internal bytecode offsets.

## Quick start

Install the Blood toolchain (see the Blood README), then:

```sh
blood build --release -o bpython    # build ./bpython
./bpython script.py                 # compile and run .py directly
./bpython -c "import re; print(re.findall(r'\w+', 'hello bpython'))"
./bpython -m unittest ...           # run stdlib modules with -m
```

Regenerate the tables under `src/gen/` after adding a native function, a
static type, or a static name:

```sh
python3 tools/gen.py           # rewrite src/gen/
python3 tools/gen.py --check   # fail if src/gen/ is stale
```

## Documentation

| Document | Contents |
|----------|----------|
| [DESIGN.md](DESIGN.md) | Architecture, invariants, and trade-offs |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Build, test, code style, and PR guide |
| [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) | Community standards |
| [.github/SECURITY.md](.github/SECURITY.md) | Security reporting policy |
| [doc/roadmap.md](doc/roadmap.md) | Milestones and remaining work |
| [doc/experiments.md](doc/experiments.md) | Measurements behind design choices |
