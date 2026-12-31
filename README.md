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

## Non-goals

- The CPython C API and third-party C extension modules.
- `ctypes`.
- Matching CPython's object layout or internal bytecode offsets.

## Quick start

Install the Blood toolchain pinned in `package.blood`, then build:

```sh
blood toolchain install 0.0.28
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

Measured on Linux x86-64, Blood `0.0.28` (CPython suite measured on
`0.0.25`), release build, Python 3.12.3.
Run `python3.12 tools/run_cpython_tests.py` and
`python3.12 tools/difftest.py` to reproduce.

| Check | Result |
|-------|--------|
| `blood lint` | clean (exit 0, gated in CI) |
| `blood test` | 452 / 452 |
| Stdlib compile (`tools/check_stdlib_compile.py`) | 755 / 755 modules |
| Differential (`tools/difftest.py`, `.pyc` and `--no-pyc`) | 1,342 / 1,412 and 1,341 / 1,411, 0 regressions |
| CPython `Lib/test/` (`tools/run_cpython_tests.py`) | 34,687 passing cases, 406 suites |

The CPython run has one real failure (`test_builtin` pty test), six
`_testcapi` import errors in `test_sqlite3`, and one environment-only
crash (`test_ioctl`, no `/dev/tty`). Thirteen audited `_testcapi`
methods are skipped transparently. See
[doc/roadmap.md](doc/roadmap.md) for what is left.

## Performance

End-to-end timings including `import site` startup, median of 7 runs
(commit `9bdee13`); `>1.0x` means bpython is faster. Full methodology
in [doc/experiments.md](doc/experiments.md).

| Workload | Speedup |
|----------|---------|
| `startup_pyc` | 1.10x |
| `compile_100fn` | 1.04x |
| `mt_4threads` | 1.09x |
| `int_loop` | 1.33x |
| `dict_list` | 0.94x |
| `gen_itertools` | 0.97x |
| `str_fmt` | 0.83x |
| `float_math` | 0.89x |
| `oop_dispatch` | 0.72x |
| `fib_rec` | 0.61x |
| **Compute geomean** | **0.88x** |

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
