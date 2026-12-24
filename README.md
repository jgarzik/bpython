# bpython

[![CI](https://github.com/jgarzik/bpython/actions/workflows/ci.yml/badge.svg)](https://github.com/jgarzik/bpython/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

A free-threaded Python 3.12 interpreter written in pure safe
[Blood](https://blood-lang.org), ported from
[apython](https://github.com/jgarzik/apython).

bpython compiles and executes `.py` source files and CPython 3.12 `.pyc`
bytecode directly, runs CPython's unmodified `stdlib/` modules across
multiple OS threads with no GIL, and passes 806 / 1401 differential tests
against CPython 3.12. See [doc/roadmap.md](doc/roadmap.md) for remaining
milestones and documented safe-Blood limits.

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
