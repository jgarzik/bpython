# Blood notes

Idioms and limits of Blood that shape this code base. The language
reference is the `blood` skill in the Blood repository; this page lists
only what bpython code trips over.

## Syntax and types

- `let` bindings are mutable. There is no `let mut`.
- A bare literal with no type from its context is refused: write
  `let n: u64 = 0`.
- There is no `as`. Convert with `x.to_u64()`, `x.to_i64()`, `x.to_u8()`.
  A `bool` has no integer conversion; write `if b { 1 } else { 0 }`.
- A character literal takes the integer type of its slot: `c == 'a'`
  works for `u8` and `u32`.
- Integer arithmetic traps on overflow. Mark a function `@overflow(wrap)`
  when wrapping is intended; division stays checked.
- A float literal with no type from its context is refused, as an `if`
  branch or a method receiver: write `let z: f64 = if neg { -0.0 } else
  { 0.0 }`. `0.0 - r` loses the sign of zero; use `-r`.
- `~x` is bitwise not. Shifts by the width or more trap.
- Strings have no `+`. Interpolate: `"$name: ${expr}"`. `$$` is a dollar.
  A string literal cannot continue across lines.
- A slice of a `str` kept in a local needs `let s: view str = x[a..b]`.
  A view cannot outlive what it borrows; copy with `"${x[a..b]}"`.
- String literals accept `\u{e9}`, `\x01` and `\0`. `r"..."` is verbatim
  and does not interpolate.
- A shift amount must have the type of the shifted value.
- Every `fn`, private or not, shares the package namespace, so two files
  cannot define the same name. Prefix helpers by module.
- A `const` integer array is static data: indexing it copies nothing, and
  tables of tens of thousands of entries type-check quickly.
- A `for k in a..b` variable is `u64`; convert with `k.to_i64()` where
  a signed value is needed.
- `let (a, _) = f()` discards a tuple field.
- `.to_u64()` on a negative `i64` traps unless the function is
  `@overflow(wrap)`.
- A `Vec` field of a read (non-`mut`) struct parameter cannot be bound
  to a local; index `s.field[i]` directly.
- `match` works on integer `const`s. An enum payload cannot be mutated in
  place.

## Ownership

- A parameter is a read borrow unless it says `mut` or `move`; the call
  site repeats the keyword: `f(w, mut t)`.
- A call that takes `mut t` cannot have an argument that is itself a call
  taking `mut t`. Bind the inner result first:

  ```blood
  let e = exc_new(w, mut t, tp, args)
  raise_obj(w, mut t, e)
  ```

- `Vec<T>` auto-borrows to a `[T]` parameter. `a.to_vec()` copies a slice.
- `v.truncate(n)` drops the tail; `v.pop()` and `v.remove(i)` can fail
  with `NotFound`, so prefer indexing and `truncate`.

## Failures and services

- `fails { PyErr }` lists what a function may raise; `?` propagates.
  `expr ?? default` substitutes a default for any failure.
- `try { ... } catch { PyErr { .. } => value }` handles a failure. The
  `try` block is an expression; bind it with `let` before using it.
- `defer call(...)` runs at scope exit, including when a failure
  propagates, and once per iteration inside a loop body.
- `errdefer call(...)` runs only when a failure propagates. `defer` and
  `errdefer` take one call whose arguments contain no nested call.
- Inside a `catch` arm the Python exception is still pending. Call
  `err_clear` before raising a replacement, or `fail PyErr {}` to
  propagate it.
- A function with no result cannot end with a call that returns a value,
  even with `?`. Write `let _ = f(...)?`.
- `expr ?? default` on a call that cannot fail is a type error.
- Every runtime function needs `needs { Sys }`. A test wraps its body in
  `provide { Sys } { ... }`.

## What safe Blood cannot do

- A function pointer type cannot carry `needs` or `fails`, and closures
  cannot be stored. Natives are dispatched by generated `match`.
- There are no raw pointers; all shared mutable state is the atomic word
  array in `World`.
- A native stack overflow kills the process, so recursion that follows
  user data must be bounded with `enter` and `leave`.
- There is no tail-call guarantee.
