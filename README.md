# bpython

[![CI](https://github.com/jgarzik/bpython/actions/workflows/ci.yml/badge.svg)](https://github.com/jgarzik/bpython/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**Run Python 3.12 threads in parallel across CPU cores.**

bpython is a Python interpreter for Linux x86-64 and ARM64. It runs Python
source and CPython 3.12 bytecode, bundles the Python 3.12.16 standard library
and includes an interactive REPL.

Pure Python threads can execute bytecode on multiple cores without a global
interpreter lock (GIL). The first use of the [C API](doc/c-api.md#threads)
enables a GIL for compatibility with native extensions.

The compiler, virtual machine, allocator and garbage collector use safe
[Blood](https://blood-lang.org). The [design](DESIGN.md) explains how the
interpreter shares objects across threads and isolates calls to C libraries.

## Quick start

Download a [Linux release](https://github.com/jgarzik/bpython/releases)
and follow the [installation instructions](doc/user-guide.md#installing)
for your package. Try a command, then start the REPL.

```sh
bpython -c "from statistics import mean; print(mean([2, 4, 6]))"
bpython
```

### Build from source

Install the [build dependencies](CONTRIBUTING.md#prerequisites), including
Clang 18 or newer on ARM64. Run these commands from the repository root.

```sh
blood toolchain install 0.0.30
blood build --release -o bpython
./bpython -c "import sys; print(sys.version)"
```

See the [user guide](doc/user-guide.md) for scripts, modules and bytecode.

## Conformance

bpython targets CPython 3.12.16. The [offline test selection][coverage]
covers 417 of CPython's 492 test modules. Some tests require other platforms,
native fixtures or special resources. A module can skip individual
tests, so these counts give only a partial picture of compatibility.

Native extension support is incomplete. On Linux x86-64, bpython and
CPython 3.12.16 produced the same outcome for each of the 55,320 tests
collected from the [unmodified NumPy 2.6.0 wheel][numpy]. Other extensions
may require [C API features still on the roadmap](doc/roadmap.md).

[coverage]: doc/cpython-coverage.md
[numpy]: doc/experiments.md#numpy-test-outcomes

### Project regression checks

The project also [compares scripts][checks] on both interpreters, from
source and bytecode. At `d7fe16d` on Linux x86-64, 1,567 of 1,568 runnable
scripts matched in both modes. Under severe memory pressure, bpython can
terminate where CPython raises `MemoryError`. See the
[roadmap](doc/roadmap.md#1-conformance-burn-down) for this and other gaps.

[checks]: CONTRIBUTING.md#differential-tests-and-benchmarks

## Performance

On four cores, the release build ran a four-thread Python integer loop
**1.58x as fast as CPython 3.12.16**. The same program took 30.41 ms on
one core and 16.38 ms on four with bpython. CPython took about 26 ms in
both cases.

CPython was faster on six of seven single-threaded compute workloads.
The geometric mean of bpython's speed relative to CPython was **0.86x**
for the release build and **0.90x** with profile-guided optimization.

These [benchmarks](doc/experiments.md#blood-0030-benchmarks) compare
bpython `d7fe16d` with an optimized CPython build on Linux x86-64.
Each timing includes interpreter startup.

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

bpython is a port of [apython](https://github.com/jgarzik/apython).
