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

[Linux CI at `1747b3a`][ci] used Blood `0.0.29`. Both architectures
passed lint and reported zero regressions against the differential
test floor.

[ci]: https://github.com/jgarzik/bpython/actions/runs/53190626951

| Check | x86-64 | AArch64 |
|-------|-------:|--------:|
| Blood unit tests | 468 / 468 | 468 / 468 |
| Stdlib modules compiled | 755 / 755 | 755 / 755 |
| Differential, default | 1,505 / 1,506 | 1,505 / 1,506 |
| Differential, `--no-pyc` | 1,506 / 1,507 | 1,505 / 1,506 |

At `1747b3a`, a local Ubuntu 26.04 x86-64 run of
`python3.12 tools/run_cpython_tests.py --jobs 6` covered 415 suites.
It recorded 36,784 passes, 2,246 skips, four failures and eight errors.
The [known failures](tests/cpython_known_failures.txt) account for ten
of these cases, including two version 2 marshal identity checks. The
other two were the CSV quoting difference and the TLS 1.3 reset race.
See the [roadmap](doc/roadmap.md#1-conformance-burn-down) for remaining
differences and host dependencies.

## Performance

At `0afc2bd`, the seven compute workloads averaged **1.17x CPython**
in plain release and **1.19x** with profile-guided optimization (PGO).
Each speedup divides CPython 3.12.3 time by bpython time. Values above
1.00x favor bpython.

| Workload | Plain release | PGO |
|----------|--------------:|----:|
| `startup_pyc` | 1.03x | 1.11x |
| `compile_100fn` | 1.04x | 1.14x |
| `mt_4threads` | 1.16x | 1.20x |
| `int_loop` | 1.75x | 1.70x |
| `dict_list` | 1.13x | 1.17x |
| `gen_itertools` | 1.09x | 1.15x |
| `str_fmt` | 1.20x | 1.30x |
| `float_math` | 1.26x | 1.25x |
| `oop_dispatch` | 1.00x | 0.99x |
| `fib_rec` | 0.92x | 0.94x |
| **Compute geometric mean** | **1.17x** | **1.19x** |

`tools/bench.py --rounds 21` measures median whole-process time, including
startup and `import site`. All processes shared one CPU core, including
the four threads in `mt_4threads`. The compute mean excludes startup,
compilation and threading. See the [measurement protocol][protocol].

[protocol]: doc/experiments.md#interpreter-specialization-and-standard-codecs

## Documentation

| Document | Contents |
|----------|----------|
| [doc/user-guide.md](doc/user-guide.md) | Running bpython: flags, REPL, `.pyc`, env vars |
| [DESIGN.md](DESIGN.md) | Architecture, invariants, trade-offs |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Build, test, code style, PR guide |
| [doc/roadmap.md](doc/roadmap.md) | Remaining work |
| [doc/experiments.md](doc/experiments.md) | Measurements behind design choices |
| [doc/blood-notes.md](doc/blood-notes.md) | Blood idioms and limits |
| [.github/SECURITY.md](.github/SECURITY.md) | Security reporting policy |
