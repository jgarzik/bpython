# bpython

[![CI](https://github.com/jgarzik/bpython/actions/workflows/ci.yml/badge.svg)](https://github.com/jgarzik/bpython/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

A free-threaded Python 3.12 interpreter written in pure safe
[Blood](https://blood-lang.org), ported from
[apython](https://github.com/jgarzik/apython).

bpython compiles and executes `.py` source files and CPython 3.12 `.pyc`
bytecode directly, runs CPython's unmodified `stdlib/` modules across
multiple OS threads with no GIL, bootstraps CPython's own
`importlib._bootstrap`, and passes **869 / 1401** differential tests
against CPython 3.12 (0 regressions; **77 / 77** probed stdlib modules
cold-import cleanly). See [doc/roadmap.md](doc/roadmap.md) for remaining
milestones and documented safe-Blood limits.

## Conformance & Benchmarks

Measured on Linux x86-64 (Blood 0.0.20, release build, median of 5 runs
against `/usr/bin/python3.12`; `>1.0x` means bpython is faster). See
[doc/experiments.md](doc/experiments.md) for full methodology and history.

### Conformance summary

| Suite | Result |
|-------|--------|
| Blood unit tests (`blood test`) | **452 / 452** passed |
| Differential suite (`tools/difftest.py`) | **869 / 1401** passed (62.0%, 0 regressions) |
| Extended stdlib cold-import probe | **77 / 77** modules (100%) |
| CPython `Lib/test/test_random` (`-m unittest`) | **101 / 101** passed (3 skipped) |
| CPython `Lib/test/test_csv` (`-m unittest`) | **117 / 120** non-skipped passed (6 skipped) |
| CPython `Lib/test/test_binascii` (`-m unittest`) | **68 / 72** non-skipped passed (1 skipped) |
| CPython `Lib/test/test_zlib` (`-m unittest`) | **60 / 72** non-skipped passed (4 skipped) |

### Performance vs CPython 3.12

| Workload | bpython | CPython 3.12 | Speedup |
|----------|---------|--------------|---------|
| `startup_py` (direct `.py`, full `importlib` + `TextIOWrapper`) | 3.25 ms | 9.31 ms | **2.87x** |
| `startup_pyc` (`.pyc`) | 3.07 ms | 8.64 ms | **2.81x** |
| `compile_100fn` (compile + run 100 funcs) | 3.68 ms | 9.12 ms | **2.48x** |
| `mt_4threads` (4 pure-Python OS threads, no GIL) | 30.31 ms | 44.68 ms | **1.47x** |
| `dict_list` (50k dict/list comprehension) | 9.51 ms | 13.68 ms | **1.44x** |
| `str_fmt` (25k f-string formatting) | 9.91 ms | 11.53 ms | **1.16x** |
| `gen_itertools` (200k generator + `islice`) | 13.75 ms | 12.52 ms | 0.91x |
| `int_loop` (1M integer loop) | 76.78 ms | 55.70 ms | 0.73x |
| `float_math` (150k `sin` + `sqrt`) | 32.99 ms | 18.94 ms | 0.57x |
| `fib_rec` (`fib(26)` recursive) | 29.09 ms | 15.10 ms | 0.52x |
| `oop_dispatch` (150k method calls) | 33.79 ms | 17.34 ms | 0.51x |
| **7-workload single-threaded compute geomean** | — | — | **0.78x** |

## Goals

- Conformance with CPython 3.12.x, judged by CPython's own test suite.
- Written in safe Blood only: no FFI and no `std.Unsafe`.
- Free-threaded: bytecode runs in parallel on several cores, with no GIL.
- Fast on Linux x86-64 and correct on Linux AArch64.
- Run CPython's standard library unmodified.

## Non-goals

- The CPython C API and native extension modules.
- `ctypes` and any module that needs a C library the Blood standard
  library does not replace.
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
