# Blood notes

Idioms, tooling, and limits of Blood that shape this code base. The full
language guide ships with the Blood repository; this page captures what
bpython developers run into most often.

## Runtime and compiler conventions

- Add global words to `tools/globals.txt` and run `tools/gen.py`.
  A dash reserves a word. Keep multiword groups contiguous because
  runtime code uses offsets within them.
- Keep the guard returned by a lock acquisition. Move it into the
  unlock operation exactly once. Use `defer` when all exits share
  the same release point. Wrap blocking host calls in `detached`
  so the thread reattaches on every return.
- Keep typed arena IDs through parsing, validation and emission.
  Use `Option` for absent children and names. An empty string can be
  a present value.
- Add curses operations to the shared list in `tools/gen.py` so the
  Blood enum and C switch use the same numbers. Keep window and panel
  handles distinct across the service interface.

## Standard library APIs at Python boundaries

Use `into_str()` on a finished byte buffer to transfer its storage.
Use `to_str()` when the caller still needs the bytes. Reserve
`into_str_lossy()` for boundaries that permit replacement characters.

Use `push_scalar` for Unicode scalars. Python strings can also contain
lone surrogates. `str_utf8` preserves their three-byte encoding for
internal use and `str_utf8_backslash` escapes them for error output.

Search `blood map --sig 'std.enc.*'` before adding a codec. For example,
`std.enc.hex_nibble` returns an option. The Python codec adapter maps
a missing digit to 16 so its callers can distinguish it from 0 through 15.
Use `std.enc.hex_digit_lower` and `std.enc.hex_digit_upper` for output.
For seeded IEEE CRC-32, use `std.hash.crc32_from`.

Use `std.enc.base64_decode_vec` for canonical input in both Python modes.
On rejection, the Python parser handles ignored characters, partial padding
and error precedence. Blood's lenient decoder stops at the first `=`.
Python's default mode can continue past it, as in `b"Y=Q=="`. Keep these
cases in `tests/test_binascii_native.py`.

## Syntax and types

- `let` bindings are mutable; there is no `let mut`.
- Mark every top-level item and struct field explicitly `pub` or `priv`
  (`priv` keeps internal and test-only helpers from triggering
  `unwired_export` in `blood lint`).
- A bare literal with no type from context is refused: write
  `let n: u64 = 0`.
- There is no `as`. Convert with `x.to_u64()`, `x.to_i64()`, `x.to_u8()`.
  Integer conversions do not trap. A `bool` has no integer conversion;
  write `if b { 1 } else { 0 }`.
- Compound assignment (`x += 1`, `x |= mask`) and `.is_empty()` are
  supported.
- A character literal takes the integer type of its slot: `c == 'a'` works
  for `u8` and `u32`.
- Integer arithmetic traps on overflow. Use `.wrapping_add`/`.wrapping_mul`
  or `@overflow(wrap)` when wrapping is intended; division stays checked.
  `blood lint` flags `@overflow(wrap)` on functions with no wrapping
  arithmetic.
- Float literals need a contextual type in `if` branches or as receivers:
  `let z: f64 = if neg { -0.0 } else { 0.0 }`. Use `-r` rather than
  `0.0 - r` to preserve `-0.0`.
- `~x` is bitwise not. Shifts by the bit-width or more trap; narrower
  unsigned shift counts widen automatically.
- Strings have no `+`; interpolate with `"$name: ${expr}"` (`$$` is a
  literal `$`). Multi-line block strings use `""" ... """`. `r"..."` is
  verbatim and does not interpolate.
- A slice of a `str` kept in a local needs `let s: view str = x[a..b]`.
  Copy out of a borrowed view with `"${x[a..b]}"`.
- Put helpers on the type they operate on. A private method is local to
  its file. Free functions share the package namespace `bpython`, so
  qualify them by subject when needed.
- `const` integer arrays live in static data and type-check quickly even
  at tens of thousands of entries.
- `for k in a..b` binds `u64`; convert with `k.to_i64()` when signed.
  Use `for ... else` for search loops (`let found = for ... { break true }
  else { false }`), `if x is .Variant`, and `let ... else`.
- `match` works on integer `const`s. Enum payloads cannot be mutated in
  place.
- A `Vec` field of a read-borrowed struct parameter cannot be bound to a
  local; index `s.field[i]` directly.

## Ownership

- Use `OwnedRef.retain` to pin a borrowed callback across Python calls.
  Use `OwnedRef.adopt` when the caller already owns the reference.
  Pair both with `defer OwnedRef.release(move ref, w, mut t)`. The
  `Val` from `ref.borrow()` needs its own reference if it escapes.

- Parameters are read borrows unless marked `mut` or `move`; call sites
  repeat `mut` or `move` (`f(w, mut t)`).
- A call taking `mut t` cannot nest another call taking `mut t` in its
  arguments; bind the inner result first.
- `Vec<T>` auto-borrows to a `[T]` slice parameter. `a.to_vec()` copies a
  slice.
- Prefer indexing plus `v.truncate(n)` over `v.pop()`/`v.remove(i)`, which
  can fail with `NotFound`.

## Failures, defer, and services

- `fails { PyErr }` declares that a function may raise; `?` propagates.
  `expr ?? default` substitutes a default on failure, and is a type error
  on a call that cannot fail.
- `expr ?? NULL` on a `PyErr`-failing call leaves `Thread.exc` pending;
  either overwrite it immediately with `raise_obj` or clear it with
  `err_clear`.
- `try { ... } catch { PyErr { .. } => value }` is an expression. Inside a
  `catch` arm `Thread.exc` is still set: call `err_clear`, `err_swallow`,
  or `fail PyErr {}`.
- `defer` runs at scope exit (including on `?` propagation and per loop
  iteration); `errdefer` runs only when a failure propagates. Both accept
  a single call or a `{ ... }` block.
- A `()` function cannot end with a value-returning call, even with `?`;
  write `let _ = f(...)?`.
- Runtime functions declare `needs { Sys }`. Tests wrap bodies in
  `provide { Sys } { ... }`.

## Tooling

- Pin the compiler in `package.blood` (`toolchain: "0.0.30"`).
- Gate changes with `blood check`, `blood lint` (configured via
  `blood-lint.json`; warnings exit non-zero), and `blood test`.
- Profile hot paths with `blood profile ENTRY --lines`, `--fn NAME --asm`,
  `--static`, `--alloc`, and `--against CMD`.
- Mark cold slow paths with `@cold` or `@inline(never)` alongside small
  `@inline` fast paths.

## What safe Blood cannot do

- A stored function value cannot carry `needs` or `fails` rows (capture-
  free, effect-free `fn(T) -> R` values can be stored). Native runtime
  dispatch therefore uses generated `match` tables (`tools/gen.py`).
- There are no raw pointers in safe Blood; shared mutable heap state lives
  in the atomic word array `World.mem`, and system C libraries are bridged
  through isolated C11 shims in `src/ffi/`.
- Native stack overflows abort the process; Python-driven recursion must
  be bounded with `enter`/`leave`.
- There is no guaranteed tail-call optimization.
