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
bootstraps CPython's own `importlib._bootstrap` and `site`, and passes
**1,281 / 1,403** differential tests against CPython 3.12 (**91.3%**, 0
regressions; **755 / 755** non-test stdlib `.py` modules compile under
bpython's own compiler; **11,947** passing cases across **147** unmodified
CPython `Lib/test/` suites via `tools/run_cpython_tests.py`, with
**136 / 147** suites at 100% OK and 0 crashes/timeouts, including
`test_argparse`, `test_ast`, `test_collections`, `test_dataclasses`,
`test_enum`, `test_gc`, `test_itertools`, `test_pathlib`, `test_pickle`,
`test_pstats`, `test_pyexpat`, `test_raise`, `test_re`, `test_struct`,
`test_symtable`, `test_unicodedata`, `test_xml_etree`, and `test_zlib`).
See [doc/roadmap.md](doc/roadmap.md) for remaining work and platform limits.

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
| Differential suite (`tools/difftest.py`) | **1,281 / 1,403** passed (91.3%, 0 regressions) |
| CPython `Lib/test/` (`tools/run_cpython_tests.py`) | **11,947** passing cases across **147** suites (**136 / 147** 100% OK, 0 crashes/timeouts) |

### Performance vs CPython 3.12

End-to-end subprocess timings including full `import site` startup on both
interpreters:

| Workload | bpython | CPython 3.12 | Speedup |
|----------|---------|--------------|---------|
| `startup_py` (direct `.py`, full `importlib` + `site` + `TextIOWrapper`) | 8.57 ms | 9.83 ms | **1.15x** |
| `startup_pyc` (`.pyc`) | 10.01 ms | 11.19 ms | **1.12x** |
| `compile_100fn` (compile + run 100 funcs) | 11.25 ms | 12.96 ms | **1.15x** |
| `mt_4threads` (4 pure-Python OS threads, 300k iters/thread) | 21.91 ms | 36.45 ms | **1.66x** |
| `dict_list` (50k dict/list comprehension) | 16.14 ms | 15.78 ms | 0.98x |
| `str_fmt` (25k f-string formatting) | 14.11 ms | 15.30 ms | **1.08x** |
| `gen_itertools` (200k generator + `islice`) | 15.42 ms | 16.22 ms | **1.05x** |
| `int_loop` (1M integer loop) | 33.16 ms | 46.92 ms | **1.41x** |
| `oop_dispatch` (150k method calls) | 20.91 ms | 19.30 ms | 0.92x |
| `float_math` (150k `sin` + `sqrt`) | 20.97 ms | 23.08 ms | **1.10x** |
| `fib_rec` (`fib(26)` recursive) | 28.05 ms | 17.06 ms | 0.61x |
| **7-workload single-threaded compute geomean** | — | — | **1.00x** |

## Goals

- Conformance with CPython 3.12.x, judged by CPython's own test suite.
- Core VM, compiler, allocator, and GC written in safe Blood with no
  `std.Unsafe`; thin isolated C11 FFI shims under `src/ffi/` only where
  stdlib modules wrap system C libraries (`libssl`/`libcrypto`,
  `libsqlite3`, `libexpat`, `libz`, `libbz2`, `liblzma`, `libm`, CJK
  codec tables) or OS syscalls (`fcntl`, `mmap`, `resource`, `posix`,
  `pwd`/`grp`, `termios`, `syslog`, `locale`, `signal`, `time`,
  `AF_UNIX` sockets).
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
