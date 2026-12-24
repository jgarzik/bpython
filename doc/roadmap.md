# Roadmap

Remaining work, in order. Each milestone ends with a fresh-eyes review of
its diff and a full test run before the next begins.

## 1. Bytecode MVP

Run CPython 3.12 `.pyc` files produced by `python3.12`.

- Core objects: `int` (immediate and big), `float`, `bool`, `tuple`,
  `list`, `dict`, `set`, `bytes`, `slice`, `range`, functions, cells,
  code, frames, modules, generators, exceptions.
- Type system: static types, heap types, MRO, slots, descriptors,
  attribute lookup.
- Marshal loader and the eval loop for every 3.12 opcode.
- Built-in functions needed by the differential tests.
- Differential test runner against `python3.12`, with apython's test
  corpus.

## 2. Runtime

- Import: finders on `sys.meta_path` and `sys.path_hooks`, loaders in
  `__loader__` and `__spec__.loader`, `importlib` from the vendored
  `Lib/`, hash-checked compiled files.
- Native modules: `sys`, `_io`, `posix`, `time`, `math`, `_thread`, and
  the others CPython implements in C, within what `std.sys` exposes.
- Cycle collector.
- Threads: the shared half of biased reference counting (merge queue),
  object locks, stop-the-world, thread-exit cache flushing.
- CPython's own test suite as the conformance gate.

## 3. Source compiler

Tokenizer, parser, symbol table, code generator, and assembler in Blood,
so `./bpython script.py`, `compile()`, `eval()`, and `exec()` need no
CPython.

## 4. Final work

- Remaining modules and documented divergences.
- Performance on x86-64: inline caches, superinstructions, measured
  against CPython.
- AArch64 gate under QEMU.
- Interactive session.

## Known limits to resolve

- The allocator never returns memory to the OS and loses a thread's cache
  when the thread exits.
- OS access is limited to `std.sys`; `fork`, `exec`, pipes, `dup`, and
  `chdir` have no safe-Blood route yet.
