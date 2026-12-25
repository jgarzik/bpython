# bpython

[![CI](https://github.com/jgarzik/bpython/actions/workflows/ci.yml/badge.svg)](https://github.com/jgarzik/bpython/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

A free-threaded Python 3.12 interpreter written in safe
[Blood](https://blood-lang.org) (with isolated C11 FFI shims in `src/ffi/`
for system C libraries: OpenSSL, SQLite, Expat, libz, libbz2, and liblzma),
ported from [apython](https://github.com/jgarzik/apython).

bpython compiles and executes `.py` source files and CPython 3.12 `.pyc`
bytecode directly, provides a native interactive REPL, runs CPython's
unmodified `stdlib/` modules across multiple OS threads with no GIL,
bootstraps CPython's own `importlib._bootstrap`, and passes
**1,066 / 1,404** differential tests against CPython 3.12 (75.9%, 0
regressions; **755 / 755** non-test stdlib `.py` modules compile under
bpython's own compiler; **132 / 132** probed stdlib modules cold-import
cleanly; **1,331** passing cases across 19 unmodified CPython `Lib/test/`
suites via `tools/run_cpython_tests.py`, including 100% OK on `test_zlib`,
`test_hashlib`, `test_bz2`, `test_lzma`, `test_queue`, `test_random`,
`test_bisect`, `test_unicodedata`, and `test_select`). See
[doc/roadmap.md](doc/roadmap.md) for remaining work and platform limits.

## Conformance and benchmarks

Measured on Linux x86-64 (24 CPUs, Blood `0.0.20` pinned in
`package.blood`, release build, Python 3.12.3, median of 5 interleaved runs
via `python3.12 tools/bench.py --rounds 5`; `>1.0x` means bpython is
faster). See [doc/experiments.md](doc/experiments.md) for full methodology
and history.

### Conformance summary

| Suite | Result |
|-------|--------|
| Blood lint (`blood lint`) | **0 warnings** (gated in CI) |
| Blood unit tests (`blood test`) | **449 / 449** passed |
| Stdlib source compile (`tools/check_stdlib_compile.py`) | **755 / 755** `.py` files |
| Differential suite (`tools/difftest.py`) | **1,066 / 1,404** passed (75.9%, 0 regressions) |
| Extended stdlib cold-import probe | **132 / 132** modules (100%) |
| CPython `Lib/test/` (`tools/run_cpython_tests.py`) | **1,331** passing cases across 19 suites |

### Performance vs CPython 3.12

| Workload | bpython | CPython 3.12 | Speedup |
|----------|---------|--------------|---------|
| `startup_py` (direct `.py`, full `importlib` + `TextIOWrapper`) | 3.82 ms | 9.75 ms | **2.55x** |
| `startup_pyc` (`.pyc`) | 3.97 ms | 9.85 ms | **2.48x** |
| `compile_100fn` (compile + run 100 funcs) | 3.99 ms | 10.15 ms | **2.54x** |
| `mt_4threads` (4 pure-Python OS threads, 300k iters/thread) | 27.52 ms | 32.16 ms | **1.17x** |
| `dict_list` (50k dict/list comprehension) | 9.72 ms | 15.18 ms | **1.56x** |
| `str_fmt` (25k f-string formatting) | 11.19 ms | 12.47 ms | **1.11x** |
| `gen_itertools` (200k generator + `islice`) | 14.90 ms | 13.71 ms | 0.92x |
| `int_loop` (1M integer loop) | 23.70 ms | 37.16 ms | **1.57x** |
| `oop_dispatch` (150k method calls) | 14.16 ms | 15.75 ms | **1.11x** |
| `float_math` (150k `sin` + `sqrt`) | 22.22 ms | 19.19 ms | 0.86x |
| `fib_rec` (`fib(26)` recursive) | 20.19 ms | 14.68 ms | 0.73x |
| **7-workload single-threaded compute geomean** | — | — | **1.08x** |

## Goals

- Conformance with CPython 3.12.x, judged by CPython's own test suite.
- Core VM, compiler, allocator, and GC written in safe Blood with no
  `std.Unsafe`; thin isolated C11 FFI shims under `src/ffi/` only where
  stdlib modules wrap system C libraries (`libssl`/`libcrypto`,
  `libsqlite3`, `libexpat`, `libz`, `libbz2`, `liblzma`) or OS syscalls
  (`fcntl`, `mmap`, `resource`, `posix` fd/affinity, `signal` timers/masks).
- Free-threaded: bytecode runs in parallel on several cores, with no GIL.
- Fast on Linux x86-64 and correct on Linux AArch64.
- Run CPython's standard library unmodified.

## Non-goals

- The CPython C API and arbitrary third-party CPython C extension modules.
- `ctypes`.
- Matching CPython's object layout or internal bytecode offsets.

## Quick start

Install the Blood toolchain pinned in `package.blood` (`blood toolchain
install 0.0.20`), then:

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
