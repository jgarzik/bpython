# bpython

A Python 3.12 interpreter written in safe [Blood](https://blood-lang.org),
ported from [apython](https://github.com/jgarzik/apython).

bpython is at an early stage: the object heap, allocator, reference
counting, and `str` core exist. It does not run Python programs yet. See
[doc/roadmap.md](doc/roadmap.md) for what is planned and in what order.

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
blood build -o bpython              # build ./bpython
python3.12 tools/vendor_stdlib.py --compile   # once: compile stdlib/
python3.12 -m py_compile script.py  # bpython runs CPython 3.12 bytecode
./bpython script.py                 # finds __pycache__/script.cpython-312.pyc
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
| [doc/roadmap.md](doc/roadmap.md) | Milestones and remaining work |
| [doc/experiments.md](doc/experiments.md) | Measurements behind design choices |
