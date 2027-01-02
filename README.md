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

The Linux x86-64 [NumPy 2.6.0 wheel](doc/experiments.md#numpy-extension-loading)
matched CPython 3.12.16 on all 55,320 collected tests. Both passed
53,021, skipped 2,247, recorded 50 expected failures and had two
unexpected passes. The native C API is still incomplete.

## Goals

- Conformance with CPython 3.12.x, judged by CPython's own test suite.
- Free-threaded: bytecode runs in parallel on several cores, no GIL.
- Fast on Linux x86-64, correct on Linux AArch64.
- Run CPython's standard library unmodified.

Everything in Python 3.12 is in scope. What is still missing, such as most of
the C API, is on the [roadmap](doc/roadmap.md).

## Quick start

Install the [build dependencies](CONTRIBUTING.md#prerequisites) and the
Blood toolchain pinned in `package.blood`. Linux ARM64 requires Clang 18
or newer.

```sh
blood toolchain install 0.0.30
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

The [offline selection](doc/cpython-coverage.md) covers **417 of 492**
CPython 3.12.16 modules. The four additions ran 955 cases with 929 passes,
26 skips and no failures. The table below records the earlier survey of
413 modules at `1d2eb3b`. The denominator includes every module in
CPython 3.12.16's `--list-tests` output, including platform-specific and
opt-in tests. Each module counts
once regardless of size, so these results cannot quantify the fraction
of Python features that work.

| CPython module outcome | Modules |
|------------------------|--------:|
| Passed without skips | 239 |
| Completed with skips and no failures | 174 |
| Failed or errored | 0 |
| Outside the offline selection | 79 |
| **Total** | **492** |

The [offline survey](CONTRIBUTING.md#differential-tests-and-benchmarks)
ran 413 modules on Ubuntu 26.04 x86-64 with bpython `1d2eb3b`.
All completed without failures or errors. The second row includes
modules where every test was skipped. The SQLite suite uses an isolated
C extension that exports the two integer limits it needs from `_testcapi`.
See the [roadmap](doc/roadmap.md#1-conformance-burn-down) for remaining gaps.
The [case comparison](CONTRIBUTING.md#differential-tests-and-benchmarks)
also reports differences in skips, expected failures and test collection.

### Project regression checks

[Linux CI at `b049592`][ci] compared bpython with CPython on 1,513 project
test files. Depending on architecture and bytecode mode, 1,505 or 1,506
matched, six or seven failed on CPython and one differed on bpython
(`test_memory_exhausted`). Both architectures passed all 468 Blood unit
tests and compiled all 755 selected stdlib files.

[ci]: https://github.com/jgarzik/bpython/actions/runs/53191648469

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
