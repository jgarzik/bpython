# bpython

[![CI](https://github.com/jgarzik/bpython/actions/workflows/ci.yml/badge.svg)](https://github.com/jgarzik/bpython/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

A free-threaded Python 3.12 interpreter written in safe
[Blood](https://blood-lang.org) (with isolated C11 FFI shims in `src/ffi/`
for direct-linked permissive system libraries — OpenSSL, SQLite, Expat,
libz, libbz2, liblzma, ncursesw/panelw — plus runtime `dlopen` shims for
optional `libgdbm`, `libgdbm_compat`, and `libreadline`/`libedit`), ported
from [apython](https://github.com/jgarzik/apython).

bpython compiles and executes `.py` source files and CPython 3.12 `.pyc`
bytecode directly, provides a native interactive REPL, runs CPython's
unmodified `stdlib/` modules across multiple OS threads with no GIL,
bootstraps CPython's own `importlib._bootstrap`, `site`, `venv`, and
`ensurepip`/`pip` (supporting offline/online pure-Python third-party wheel
installation), and passes **1,326 / 1,409** differential tests against
CPython 3.12 (**94.1%**, 0 regressions) in both `.pyc` and `--no-pyc`
modes (both gated in CI; **755 / 755** non-test stdlib `.py` modules
compile under bpython's own compiler; **31,854** passing cases across
**394** unmodified CPython `Lib/test/` suites via
`tools/run_cpython_tests.py`, with **393 / 394** suites at 100% OK, **0**
failures, and 0 crashes/timeouts, including `test_argparse`, `test_array`,
`test_asyncgen`, `test_asyncio` (27 of 28 non-Windows submodules including
`test_tasks`, `test_taskgroups`, `test_eager_task_factory`, `test_events`,
`test_futures`, `test_unix_events`, `test_base_events`), `test_audit`,
`test_buffer`, `test_builtin`, `test_c_locale_coercion`, `test_cmd_line`,
`test_cmd_line_script`, `test_code`, `test_codecs`,
`test_codecencodings_{cn,hk,iso2022,jp,kr,tw}`, `test_collections`,
`test_compileall`, `test_concurrent_futures`, `test_contextlib`,
`test_cprofile`, `test_dataclasses`, `test_dbm`, `test_dbm_gnu`,
`test_dbm_ndbm`, `test_descr`, `test_email`, `test_enum`, `test_epoll`,
`test_exceptions`, `test_fcntl`, `test_fork1`, `test_frozen`,
`test_ftplib`, `test_functools`, `test_future_stmt`, `test_gc`,
`test_generators`, `test_grammar`, `test_hash`, `test_httplib`,
`test_imaplib`, `test_importlib`, `test_inspect`, `test_int`,
`test_isinstance`, `test_itertools`, `test_json`, `test_lib2to3` (all 7
submodules), `test_listcomps`, `test_long`, `test_mailbox`, `test_math`,
`test_mmap`, `test_multiprocessing_fork`,
`test_multiprocessing_forkserver`, `test_multiprocessing_spawn`,
`test_opcodes`, `test_ordered_dict`, `test_os`, `test_pathlib`,
`test_patma`, `test_pdb`, `test_poll`, `test_posix`, `test_print`,
`test_profile`, `test_pydoc`, `test_pyexpat`, `test_queue`, `test_re`,
`test_readline`, `test_repl`, `test_sax`, `test_sched`, `test_select`,
`test_selectors`, `test_shelve`, `test_signal`, `test_site`,
`test_source_encoding`, `test_ssl`, `test_statistics`, `test_struct`,
`test_super`, `test_support`, `test_sys`, `test_syslog`, `test_tarfile`,
`test_tempfile`, `test_termios`, `test_thread`, `test_threading`,
`test_threading_local`, `test_threadsignals`, `test_trace`,
`test_traceback`, `test_tracemalloc`, `test_type_comments`,
`test_type_params`, `test_typing`, `test_unicodedata`, `test_unittest`,
`test_urllib`, `test_utf8_mode`, `test_venv`, `test_warnings`,
`test_xml_etree`, `test_xml_etree_c`, `test_zipfile`, `test_zlib`, and
`test_zoneinfo`).
See [doc/roadmap.md](doc/roadmap.md) for remaining work and platform limits.

## Conformance and benchmarks

Measured on Linux x86-64 (24 CPUs, Blood `0.0.25` pinned in
`package.blood`, release build, Python 3.12.3, median of 7 interleaved runs
via `python3.12 tools/bench.py --rounds 7`; `>1.0x` means bpython is
faster). See [doc/experiments.md](doc/experiments.md) for full methodology
and history.

### Conformance summary

| Suite | Result |
|-------|--------|
| Blood lint (`blood lint`) | **0 warnings** (gated in CI) |
| Blood unit tests (`blood test`) | **451 / 451** passed |
| Stdlib source compile (`tools/check_stdlib_compile.py`) | **755 / 755** `.py` files |
| Differential suite (`tools/difftest.py`) | **1,326 / 1,409** passed (94.1%, 0 regressions) |
| Differential suite, source-only (`tools/difftest.py --no-pyc`) | **1,326 / 1,409** passed (94.1%, 0 regressions, gated in CI) |
| CPython `Lib/test/` (`tools/run_cpython_tests.py`) | **31,854** passing cases across **394** suites (**393 / 394** 100% OK, **0** failures, 0 crashes/timeouts) |
| 3rd-party packaging (`tests/test_venv_pip_wheel.py`) | `venv` + `ensurepip` + `pip install` wheel + `.pyc` + `importlib.metadata` OK |

### Performance vs CPython 3.12

End-to-end subprocess timings including full `import site` startup on both
interpreters (commit `9bdee13`):

| Workload | bpython | CPython 3.12 | Speedup |
|----------|---------|--------------|---------|
| `startup_py` (direct `.py`, full `importlib` + `site` + `TextIOWrapper`) | 12.46 ms | 9.95 ms | 0.80x |
| `startup_pyc` (`.pyc`) | 11.55 ms | 12.69 ms | **1.10x** |
| `compile_100fn` (compile + run 100 funcs) | 13.17 ms | 13.72 ms | **1.04x** |
| `mt_4threads` (4 pure-Python OS threads, 300k iters/thread) | 33.09 ms | 35.90 ms | **1.09x** |
| `dict_list` (50k dict/list comprehension) | 19.83 ms | 18.66 ms | 0.94x |
| `str_fmt` (25k f-string formatting) | 20.54 ms | 17.04 ms | 0.83x |
| `gen_itertools` (200k generator + `islice`) | 17.54 ms | 16.97 ms | 0.97x |
| `int_loop` (1M integer loop) | 35.30 ms | 46.83 ms | **1.33x** |
| `oop_dispatch` (150k method calls) | 22.26 ms | 15.93 ms | 0.72x |
| `float_math` (150k `sin` + `sqrt`) | 25.41 ms | 22.50 ms | 0.89x |
| `fib_rec` (`fib(26)` recursive) | 30.55 ms | 18.57 ms | 0.61x |
| **7-workload single-threaded compute geomean** | — | — | **0.88x** |

## Goals

- Conformance with CPython 3.12.x, judged by CPython's own test suite.
- Core VM, compiler, allocator, and GC written in safe Blood with no
  `std.Unsafe`; thin isolated C11 FFI shims under `src/ffi/` split into
  direct-linked permissive libraries (`libssl`/`libcrypto`, `libsqlite3`,
  `libexpat`, `libz`, `libbz2`, `liblzma`, `libncursesw`/`libpanelw`,
  `libm`, CJK codec tables), runtime-`dlopen` optional libraries
  (`libgdbm`, `libgdbm_compat`, `libreadline`/`libedit` with zero
  link-time GPL dependency), and OS syscalls (`fcntl`, `mmap`, `resource`,
  `posix`, `_posixsubprocess`, `pwd`/`grp`, `termios`, `syslog`, `locale`,
  `signal`, `time`, `_posixshmem`, `_multiprocessing`, `AF_UNIX`/`SCM_RIGHTS`
  sockets).
- Free-threaded: bytecode runs in parallel on several cores, with no GIL.
- Fast on Linux x86-64 and correct on Linux AArch64.
- Run CPython's standard library unmodified.

## Non-goals

- The CPython C API and arbitrary third-party CPython C extension modules.
- `ctypes`.
- Matching CPython's object layout or internal bytecode offsets.

## Quick start

Install the Blood toolchain pinned in `package.blood` (`blood toolchain
install 0.0.25`), then:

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
