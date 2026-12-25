# bpython

[![CI](https://github.com/jgarzik/bpython/actions/workflows/ci.yml/badge.svg)](https://github.com/jgarzik/bpython/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

A free-threaded Python 3.12 interpreter written in safe
[Blood](https://blood-lang.org) (with isolated C11 FFI shims in `src/ffi/`
for system C libraries: OpenSSL, SQLite, Expat, libbz2, and liblzma),
ported from [apython](https://github.com/jgarzik/apython).

bpython compiles and executes `.py` source files and CPython 3.12 `.pyc`
bytecode directly, provides a native interactive REPL, runs CPython's
unmodified `stdlib/` modules across multiple OS threads with no GIL,
bootstraps CPython's own `importlib._bootstrap`, and passes
**1,007 / 1,405** differential tests against CPython 3.12 (71.7%, 0
regressions; **755 / 755** non-test stdlib `.py` modules compile under
bpython's own compiler; **132 / 132** probed stdlib modules cold-import
cleanly; **1,089** passing cases across 18 unmodified CPython `Lib/test/`
suites via `tools/run_cpython_tests.py`). See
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
| Differential suite (`tools/difftest.py`) | **1,007 / 1,405** passed (71.7%, 0 regressions) |
| Extended stdlib cold-import probe | **132 / 132** modules (100%) |
| CPython `Lib/test/` (`tools/run_cpython_tests.py`) | **1,089** passing cases across 18 suites |

### Performance vs CPython 3.12

| Workload | bpython | CPython 3.12 | Speedup |
|----------|---------|--------------|---------|
| `startup_py` (direct `.py`, full `importlib` + `TextIOWrapper`) | 3.70 ms | 9.83 ms | **2.66x** |
| `startup_pyc` (`.pyc`) | 3.82 ms | 8.82 ms | **2.31x** |
| `compile_100fn` (compile + run 100 funcs) | 4.48 ms | 9.40 ms | **2.10x** |
| `mt_4threads` (4 pure-Python OS threads, 300k iters/thread) | 29.22 ms | 33.00 ms | **1.13x** |
| `dict_list` (50k dict/list comprehension) | 11.18 ms | 14.88 ms | **1.33x** |
| `str_fmt` (25k f-string formatting) | 12.84 ms | 13.24 ms | **1.03x** |
| `gen_itertools` (200k generator + `islice`) | 16.29 ms | 13.70 ms | 0.84x |
| `int_loop` (1M integer loop) | 50.92 ms | 37.45 ms | 0.74x |
| `oop_dispatch` (150k method calls) | 31.86 ms | 13.53 ms | 0.42x |
| `float_math` (150k `sin` + `sqrt`) | 27.72 ms | 18.53 ms | 0.67x |
| `fib_rec` (`fib(26)` recursive) | 31.80 ms | 16.01 ms | 0.50x |
| **7-workload single-threaded compute geomean** | — | — | **0.74x** |

## Goals

- Conformance with CPython 3.12.x, judged by CPython's own test suite.
- Core VM, compiler, allocator, and GC written in safe Blood with no
  `std.Unsafe`; thin isolated C11 FFI shims under `src/ffi/` only where
  stdlib modules wrap system C libraries (`libssl`/`libcrypto`,
  `libsqlite3`, `libexpat`, `libbz2`, `liblzma`) or OS syscalls (`fcntl`,
  `mmap`, `resource`, `signal` timers).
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
