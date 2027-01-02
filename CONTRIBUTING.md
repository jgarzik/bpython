# Contributing

Welcome. bpython is a free-threaded Python 3.12 interpreter in Blood.
New contributors usually start with a differential test in `tests/`
and the native function behind it. Read [DESIGN.md](DESIGN.md) for the
architecture and [doc/blood-notes.md](doc/blood-notes.md) for Blood
idioms and limits relevant to this code base.

## Prerequisites

- **Blood toolchain:** pinned in `package.blood` (`toolchain: "0.0.30"`).
  Install with `blood toolchain install 0.0.30` (or fetch the release
  archive from `anomalyco/blood`).
- **Clang** 16 or newer on Linux x86-64 and 18 or newer on Linux ARM64.
  On Debian 12 ARM64 install `clang-19` and `lld-19`. Set `BLOOD_CC`
  to select a specific Clang binary.
- **Python 3.12:** used by code generators and as the oracle for
  differential tests.
- **Native C libraries (Ubuntu/Debian):**

```sh
sudo apt-get install -y \
  zlib1g-dev libssl-dev libsqlite3-dev libbz2-dev liblzma-dev \
  libexpat1-dev libffi-dev libncurses-dev libpython3.12-testsuite \
  libpython3.12-dev
```

## Build and test

Use CPython 3.12.16 for `tools/gen_builtin_docs.py` and `tools/gen.py`.
The former records docstrings, signatures and member descriptors.
The latter compiles the frozen modules from the bundled library.
Marshalled bytecode varies across patch releases. To refresh the library,
run `python3.12 tools/vendor_stdlib.py /path/to/cpython` against a checkout
with the `v3.12.16` tag, then regenerate the tables.

```sh
python3.12 tools/gen.py             # regenerate src/gen/ after adding a native
blood check                         # type-check everything
blood lint                          # lint (no findings; gated in CI)
blood test                          # run the Blood unit tests
blood build --release -o bpython    # build ./bpython
```

CI also fails on lint advice, which leaves the exit status of `blood lint`
at 0. Fix the finding; a type that must not be copied goes under `affine`
in `blood-lint.json`.

The built-in and Decimal type docstrings come from CPython 3.12 under the
[Python license](LICENSE.python). Run `python3.12 tools/gen_builtin_docs.py`
after changing built-in registrations or Decimal constructor signatures.

Run long builds and test suites under `nice`. Verify all generated tables
and C11 shims before committing:

```sh
python3.12 tools/gen.py --check
python3.12 tools/gen_builtin_docs.py --check
python3.12 tools/gen_opcodes.py --check
python3.12 tools/gen_unicode.py --check
python3.12 tools/gen_unicodedata.py --check
python3.12 tools/gen_float_cases.py --check
python3.12 tools/gen_codec_vectors.py --check
python3.12 tools/check_str_cases.py
cc -std=c11 -Wall -Wextra -Wpedantic -Werror -fsyntax-only src/ffi/*.c
cc -std=gnu11 -O2 -o /tmp/stack_switch_test \
  tests/ffi/stack_switch_test.c -lffi -lpthread && /tmp/stack_switch_test
```

`nis` is missing from the reference Pythons, so a test of its own runs it
over a stand-in `libnsl`:

```sh
./bpython tests/ffi/nis_test.py
```

bpython compiles `.py` source files directly and also loads CPython 3.12
`.pyc` files from `__pycache__`:

```sh
./bpython script.py
./bpython -c "print(1 + 2)"
./bpython -m unittest ...
```

Precompiling `stdlib/` speeds up repeated imports and matches the
differential test suite environment:

```sh
python3.12 tools/vendor_stdlib.py --compile
```

To verify bpython's own source compiler against every non-test stdlib
module without relying on `.pyc` files:

```sh
PYTHONDONTWRITEBYTECODE=1 python3.12 tools/check_stdlib_compile.py
```

`blood build --dev --symbols -o bpython-dev` produces a binary whose traps
print a symbolic backtrace.

## Differential tests and benchmarks

Each `tests/test_*.py` runs under CPython 3.12 and `./bpython`; standard
output and exit status must match.

```sh
python3.12 tools/difftest.py              # all tests, enforce floor
python3.12 tools/difftest.py test_name    # named tests, with diffs
python3.12 tools/difftest.py --gaps DIR   # report unlisted differences
python3.12 tools/difftest.py --update     # rewrite tests/passing.txt
python3.12 tools/run_cpython_tests.py     # unmodified CPython Lib/test suites
python3.12 tools/bench.py --rounds 5      # A/B release benchmarks vs CPython
```

`tests/passing.txt` lists the tests that must pass. Any listed test that
fails is a regression and fails the run.

When building the Linux reference interpreter from source, install the
BlueZ headers (`libbluetooth-dev` on Debian) before configuring CPython.
Otherwise `test_socket_names` can report missing Bluetooth constants.
If CPython times out in `test_core_review_fixes` at the runner's 3 GiB
address-space limit, try `MALLOC_ARENA_MAX=2` on glibc to limit the
virtual memory reserved by allocator arenas.

For a conformance pass, choose a new directory outside the checkout for
`--gaps DIR`. The runner selects files outside `tests/passing.txt` and
writes each failing file's first differences to `DIR/test_name` as soon
as it finishes. It reports unusable reference cases and newly passing
files separately. Unlisted differences do not change the exit status.

Group the reports by implementation area. Run named tests while editing,
then verify the combined changes with the full suite in both cache modes.
Add confirmed passes to the floor. Remove the report directory when done.

`tests/cpython_known_failures.txt` is the reverse for the CPython suites: it
lists the tests that may fail, and any other failure fails the run.
`run_cpython_tests.py --update` rewrites it. Use that to drop tests that
pass now, or for a failure that the commit explains.

To refresh the README, run
`python3.12 tools/run_cpython_tests.py --coverage --jobs 6`. This groups
the offline selection by the vendored CPython suite's `--list-tests`
output. For example, CPython lists the children of `test_future_stmt`
separately and groups `test_lib2to3` as one module. Keep every listed
module in the denominator, including platform-specific and unselected
ones. Report successful modules with skips separately. A failure, error,
crash or timeout takes precedence over skips and known-failure filters.
Use module outcomes for the headline. Unselected modules have no case
totals, and `unittest` can report multiple skipped subtests for a single
test method. The skip column includes those subtests.

For an independent comparison, use a CPython 3.12 executable and its
matching source tree. Supply a new output directory for each run.

```sh
python3.12 tools/compare_cpython.py --lib "$CPYTHON/Lib" --output results
python3.12 tools/compare_cpython.py --output focused test_io test_monitoring
```

Without named modules the comparison uses the offline selection. Both
interpreters load the same test package. With `--lib`, CPython also uses
the specified library. The candidate uses its own standard library.
Each module runs in separate working directories with only the CPU
resource enabled. The comparison applies no skip list, race filters,
test support overrides or extension fixtures.

Inspect `summary.json` for counts and each module's JSON for case IDs,
outcomes, reasons and tracebacks. The two difference lists contain
reference-only and candidate-only pairs of case ID and status. Order and
diagnostic text do not affect equality. Repeated IDs count separately.
The worker logs completed cases before a crash or timeout. A difference,
failure, error, unexpected success, empty suite or incomplete run makes the
command exit nonzero. Matching skips count as matches, including suites
with only skips. Keep raw results local because they can include paths and
environment details.

The SQLite survey needs a C compiler and the reference interpreter's
development headers. It builds `tests/capi/limits.c` in the suite's
temporary extension directory. That module provides only `INT_MAX` and
`ULLONG_MAX` under the `_testcapi` name used by the upstream blob tests.
Other suites and the interpreter installation never see this fixture.

Run `python3.12 tools/run_cpython_tests.py --network` for live network
tests or use `--bigmem` for multi-gigabyte memory and file tests. Both
tiers are opt-in and run outside CI.

Never modify `stdlib/` to work around an interpreter bug; fix the
interpreter instead.

## Source layout

| Path | Contents |
|------|----------|
| `src/core/` | Word memory, allocator, refcounting, sync/STW, GC, bigint, thread state |
| `src/pyo/` | Object model and built-in types |
| `src/modules/` | Native standard-library extension modules and `mod_util.blood` |
| `src/capi/` | The C API: twins of objects, calls, and the loader of extension modules |
| `src/ffi/` | Isolated C11 FFI shims for system C libraries and OS syscalls |
| `src/comp/` | Lexer, parser, AST, symbol table, and bytecode compiler |
| `src/vm/` | Startup, REPL, frames, eval loop, marshal, built-in functions, importlib |
| `src/gen/` | Generated by `tools/gen*.py`; never edit by hand |
| `tools/` | Python 3.12 code generators, case checkers, test runners, `bench.py` |
| `stdlib/` | Unmodified CPython 3.12 `Lib/`; never edit |
| `tests/` | Differential tests and helper modules |

Everything lives in the single namespace `bpython`. Put operations on their
owning type and call them through the receiver (`p.eat(kind)`). Use a
module prefix for free functions when the receiver alone cannot name the
operation. Preserve names required by native dispatch and FFI bindings.

## Code style

- Wrap lines at 80 columns.
- Prefer small, readable functions grouped into logical paragraphs.
- Comments state intent or non-obvious invariants, not line-by-line
  mechanics. Document non-native `pub fn` helpers with a `///` line unless
  their name is self-explanatory.
- Match CPython 3.12 behavior, exception types, and error messages.

## References and locking

- Functions returning `Val` return a new reference unless documented as
  borrowed.
- Parameters are borrowed; take ownership with `incref` or `newref`.
- `decref(w, mut t, v)` accepts `NULL` and immediates safely and traps on
  underflow.
- Use `defer decref(w, mut t, x)` and `errdefer decref(w, mut t, x)` over
  manual release-and-refail `catch` arms.
- Consume the linear guard returned by each lock. Use
  `defer ObjectGuard.release(move guard, w, mut t)` for a whole block.
  Release the guard before `decref`, Python callbacks or blocking I/O.
- `set_slot` replaces an owned reference slot and drops the old value;
  `clear_slot` drops it and stores `NULL`.

## Errors

A function that can raise declares `needs { Sys } fails { PyErr }`.
Infallible natives omit `fails { PyErr }` (`tools/gen.py` emits `?` only
when `fails` is declared).

```blood
if n < 0 { fail value_error(w, mut t, "count must be non-negative") }
```

Use `err_swallow(w, mut t, T_ATTRIBUTE_ERROR)?` inside a `catch` arm to
clear a specific exception type and re-propagate all others:

```blood
let r = try { obj_getattr(w, mut t, v, name)? } catch {
    PyErr { .. } => {
        err_swallow(w, mut t, T_ATTRIBUTE_ERROR)?
        NULL
    }
}
```

## Adding a native type or method

Annotate a `pub fn` with `// @...` comments directly above its signature
and run `python3.12 tools/gen.py`:

```blood
// @slot T_LIST.sq_length
// @slot T_LIST.mp_length
pub fn list_length(w: World, mut t: Thread, v: Val) -> i64
    needs { Sys } {
    list_len(w, v.bits).to_i64()
}

// @meth1 T_LIST.append
pub fn list_m_append(w: World, mut t: Thread, slf: Val, x: Val) -> Val
    needs { Sys } {
    list_append(w, mut t, slf.bits, x)
    NONE
}
```

For a fallible unary, binary or ternary slot that delegates to a shared
helper, replace the wrapper function with `@forward`. Keep the original
native name for its ID. The generator supplies `w, mut t` and propagates
errors. Use the dispatch parameters `a`, `b`, `c` and `id` in the call.
Long calls can go on the next comment line, indented four spaces.

```blood
// @native unary
// @forward slot_neg slot_unary(a, SD_NEG)
```

| Annotation | Signature after `(w: World, mut t: Thread, ` |
|------------|-----------------------------------------------|
| `@meth T_X.name` | `slf: Val, args: Args) -> Val` |
| `@meth0 T_X.name` | `slf: Val) -> Val`, no arguments |
| `@meth1 T_X.name` | `slf: Val, a: Val) -> Val`, one argument |
| `@func mod.name`, `@func0`, `@func1` | same as `@meth` forms; `slf` is the module |
| `@capi int PyX_Name(object, ssize)` | `w`, `mut t`, then one parameter each: a C API function (`tools/gen_capi.py` lists the kinds) |
| `@getter T_X.name` | `slf: Val) -> Val` |
| `@setter T_X.name` | `slf: Val, v: Val)`; `v` is `NULL` for delete |
| `@slot T_X.slot` | slot's signature class, listed in `tools/gen.py` |
| `@native CLASS` | native not auto-installed on a type/module |
| `@setup` | `fn(w: World)` declaring static type layouts |
| `@modinit mod` | `d: u64)`, adds constants and types to module `mod` |

Add `class` or `static` after a `@meth` name for classmethods or
staticmethods. Append new static types to `tools/types.txt` and declare
their layout with `type_spec` in a `// @setup` function. Then run
`python3.12 -S tools/gen_type_layout.py`, which notes the size, offsets and
flags that the type has in CPython. Parse arguments with `check_args`,
`no_kwargs`, and `unpack_args` from `src/pyo/args.blood`.

## Tests

Unit tests are Blood `test` blocks in `*_tests.blood` files beside the
code they test. Prefix test helpers per file (`tdict_`, `tset_`), and keep
any test-bound `@native` helpers in `src/pyo/testsupport.blood` (not in
`*_tests.blood`, which non-test builds omit). Prefer differential tests in
`tests/` for Python-observable behavior.

## Commits

- Commit sequentially to the `updates` branch in small, logical, bisectable
  commits; never amend commits and never create CHANGELOG/NEWS files.
- Write a concise first-line summary followed by a blank line and a body
  covering what changed, why, edge cases, and verification.
- Update affected documentation in the same commit as the code change.

## Pull requests

- Push `updates` and open one PR from `updates` into `main`; never push
  feature branches.
- Before pushing, run `blood check`, `blood lint`, `blood test`,
  `python3.12 tools/difftest.py`, and `python3.12
  tools/run_cpython_tests.py`, then self-review the `main..updates`
  diff and fix all fair findings.
- Wait for CI to go green on both architectures before merging.
