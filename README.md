# bpython

[![CI](https://github.com/jgarzik/bpython/actions/workflows/ci.yml/badge.svg)](https://github.com/jgarzik/bpython/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

A free-threaded Python 3.12 interpreter written in safe
[Blood](https://blood-lang.org), ported from
[apython](https://github.com/jgarzik/apython). The core — VM, compiler,
allocator, garbage collector — uses no `std.Unsafe`; thin C11 shims in
`src/ffi/` link permissive system libraries (OpenSSL, SQLite, Expat,
libz, libbz2, liblzma, ncursesw/panelw) directly and `dlopen` optional
ones (libgdbm, libreadline) at runtime.

Run `.py` source and CPython 3.12 `.pyc` bytecode directly, use a
native REPL, and run CPython's unmodified `stdlib/` on several OS
threads with no GIL.

## Goals

- Conformance with CPython 3.12.x, judged by CPython's own test suite.
- Free-threaded: bytecode runs in parallel on several cores, no GIL.
- Fast on Linux x86-64, correct on Linux AArch64.
- Run CPython's standard library unmodified.

Everything in Python 3.12 is in scope. What is still missing, such as most of
the C API, is on the [roadmap](doc/roadmap.md).

## Quick start

Install the Blood toolchain pinned in `package.blood`, then build:

```sh
blood toolchain install 0.0.29
blood build --release -o bpython
./bpython script.py
./bpython -c "import re; print(re.findall(r'\w+', 'hello bpython'))"
./bpython                       # interactive REPL
```

Or install a prebuilt release (tarball, `.deb`, `.rpm`) from the
[GitHub releases](https://github.com/jgarzik/bpython/releases) page.

See [doc/user-guide.md](doc/user-guide.md) for the command line,
[CONTRIBUTING.md](CONTRIBUTING.md) to build and test from source.

## Conformance

Measured on Linux x86-64, Blood `0.0.29`, release build, Python 3.12.3.
Run `python3.12 tools/run_cpython_tests.py` and
`python3.12 tools/difftest.py` to reproduce.

| Check | Result |
|-------|--------|
| `blood lint` | clean (exit 0, gated in CI) |
| `blood test` | 456 / 456 |
| Stdlib compile (`tools/check_stdlib_compile.py`) | 755 / 755 modules |
| Differential (`tools/difftest.py`, `.pyc` and `--no-pyc`) | 1,413 / 1,461 and 1,412 / 1,460, 0 regressions |
| CPython `Lib/test/` (`tools/run_cpython_tests.py`) | 36,012 passing cases, 413 suites |

The CPython run has 11 failures and 8 errors in seven suites. `test_ioctl`
crashes where there is no `/dev/tty`. The runner skips 13 audited `_testcapi`
methods. See [doc/roadmap.md](doc/roadmap.md) for what is left, and
`tests/cpython_known_failures.txt` for the tests.

## Performance

End-to-end timings including `import site` startup, median of 21 runs
(Blood `0.0.29` plain release, commit `3b0dacd`); `>1.0x` means bpython
is faster. PGO builds (`tools/pgo.sh`) reach `1.04x` compute geomean.
Full methodology in [doc/experiments.md](doc/experiments.md).

| Workload | Speedup |
|----------|---------|
| `startup_pyc` | 1.16x |
| `compile_100fn` | 1.13x |
| `mt_4threads` | 1.60x |
| `int_loop` | 1.44x |
| `dict_list` | 1.08x |
| `gen_itertools` | 1.04x |
| `str_fmt` | 1.06x |
| `float_math` | 1.09x |
| `oop_dispatch` | 0.85x |
| `fib_rec` | 0.65x |
| **Compute geomean** | **1.00x** |

## Documentation

| Document | Contents |
|----------|----------|
| [doc/user-guide.md](doc/user-guide.md) | Running bpython: flags, REPL, `.pyc`, env vars |
| [DESIGN.md](DESIGN.md) | Architecture, invariants, trade-offs |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Build, test, code style, PR guide |
| [doc/roadmap.md](doc/roadmap.md) | Remaining work and platform limits |
| [doc/experiments.md](doc/experiments.md) | Measurements behind design choices |
| [doc/blood-notes.md](doc/blood-notes.md) | Blood idioms and limits |
| [.github/SECURITY.md](.github/SECURITY.md) | Security reporting policy |
