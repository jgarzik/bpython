# Design

Architecture, contracts, and trade-offs of bpython, a Python 3.12
interpreter in safe Blood. [doc/roadmap.md](doc/roadmap.md) lists what is
not built yet; this document describes only what exists and the decisions
that constrain the rest.

## Constraints that shape everything

- **Safe Blood only.** No FFI and no `std.Unsafe`, so there are no raw
  pointers and the only OS access is the `std.sys` services.
- **Free-threaded.** Several OS threads run Python at once. In safe Blood,
  threads may share only atomics and locks.
- **Reference counting plus a cycle collector.** Objects die when their
  last reference drops, as CPython's tests expect. Blood has no
  destructors, so every reference is counted by hand.
- **CPython is the specification.** Bytecode, `.pyc` format, and behavior
  are CPython 3.12's.

## Word memory

Every Python-visible object lives in `World.mem`, one fixed array of atomic
64-bit words. An address is a word index; address 0 is NULL.

```text
  word 0        never used (NULL)
  1 .. 255      global variables (G_* in core/layout.blood)
  256 ..        static region: singletons, then built-in types
  HEAP_BASE ..  allocator-managed heap
```

A function receives `w: World` as a shared borrow and reads or writes
through relaxed atomic loads and stores, which compile to plain moves. This
is the only storage safe Blood lets several threads mutate without a lock,
which is why objects are not Blood structs.

Consequences:

- Object layouts are tables of word offsets, as in assembly. Typed
  accessor functions (`str_len`, `str_char`) keep offsets out of callers.
- Bytes pack eight to a word. Code that needs a `[u8]` copies out with
  `bytes_out`.
- The heap size is fixed when the process starts.
- Built-in types and singletons sit at constant addresses, so a type check
  is a compare with an immediate.

Per-thread state (`Thread`) is an ordinary Blood struct that its thread
owns exclusively: the pending exception, allocator caches, recursion
counters. It needs no atomics.

## Values

A Python value is one NaN-boxed word (`Val`, `core/val.blood`), with
apython's encoding: a pointer is stored raw, a non-NaN float is its bits
plus `2^48`, and integers in `[-2^50, 2^50)` are immediates. A NaN has an
identity, so it is a heap object.

## Objects

Every heap object starts with a three-word header:

| Word | Holds |
|------|-------|
| `OB_REF` | Owner thread id (high half) and the owner's reference count |
| `OB_SHARED` | Other threads' reference count (high half) and the object lock |
| `OB_TYPE` | Address of the type object |

Words in front of the object address hold the allocation header and, for
types that ask for them, the cycle collector's links and the instance
`__dict__`. The allocation header is always the word just before the
object, so a block is freed without knowing its type.

## Reference counting

Counting is biased, as in apython. The owning thread updates its half of
`OB_REF` with a plain load and store. Any other thread updates the shared
half atomically. Owner id 0 marks an immortal object, which nothing counts.
One compare of the owner id against the current thread selects the path.

Deallocation runs through the type's `tp_dealloc`. Past a fixed depth, an
object is queued on the thread's work list instead, so freeing a long
chain does not overflow the native stack.

## Allocator

`core/alloc.blood` is a size-class allocator. Free blocks sit on
per-thread stacks, so the common path touches no shared state. Fresh
memory comes from a per-thread bump region refilled from the shared heap
top. The header's state byte turns a double free into a fatal error.

## Native functions

Blood function pointers cannot carry `needs` or `fails`, so a table of
native functions is not expressible. Each native gets a number, and
`tools/gen.py` generates one `match` dispatcher per signature class
(`call_unary`, `call_binary`, `call_meth`, ...) from `// @...` annotations
in the sources. A type slot or a built-in function object stores the
number.

The same script generates the static type addresses and the static name
strings, so each fact is stated once.

## Types

A type object is a fixed block of words: identity fields, then one word
per slot (`tp_repr`, `nb_add`, `sq_item`, ...). Built-in types live at
constant addresses in the static region and are immortal. `tools/types.txt`
lists them; a module declares the instance layout of its types in a
`// @setup` function and fills slots with `// @slot T_X.tp_repr`
annotations.

`pyo/typeslots.blood` holds the one table that ties a special method name
to a slot. It is used in both directions:

- A static type gets a wrapper descriptor for each slot it defines, so
  `int.__add__` exists and calls the native.
- A class defined in Python gets, for each special method found along its
  method resolution order, either the base's native (when the method is
  still the base's wrapper) or a generic native that calls the method.

Assigning a special method on a class recomputes the affected slots of
that class and its subclasses.

A type lists its direct subclasses by address, without holding references;
a class removes itself when freed.

Every exception instance has the same layout, so any two exception classes
can be combined by multiple inheritance.

## Calls

A call passes `Args`: the address of the first positional argument word,
the positional count, and a tuple of keyword names whose values follow the
positionals. Arguments are borrowed; the caller keeps them alive. Native
code that calls back into Python builds its arguments on a per-thread
argument stack.

Native recursion is counted in `Thread.native_depth` and raises
`RecursionError` at a fixed bound, because a native stack overflow is not
recoverable.

## Integers

An integer in `[-2^50, 2^50)` is an immediate. Anything larger is a heap
object holding a sign and 64-bit limbs. `core/bigint.blood` implements the
arithmetic on Blood vectors with no knowledge of the heap, which keeps it
testable on its own; `std.bigint` is not used because its limbs cannot be
read or written from outside it.

## Errors

A runtime function that can raise declares `fails { PyErr }`. `PyErr`
carries nothing; the exception object is in `Thread.exc`. Callers
propagate with `?`.

## Code and frames

A code object keeps the bytecode CPython's compiler produced and a
predecoded copy: one word per 16-bit code unit, with the opcode in the low
byte and the argument above it. An `EXTENDED_ARG` prefix is folded into
the instruction it extends and left behind as a `NOP`. Instruction indexes
are therefore CPython's, so jump offsets, the exception table, the
location table and `f_lasti` need no translation. The inline cache units
that follow some instructions are skipped; they are reserved for inline
caching.

A frame is a heap object: fixed fields, then the fast locals (arguments,
locals, cells, free variables), then the value stack. A running frame is
owned by its thread. A frame that something still refers to when it
finishes, such as a traceback, keeps its locals.

## The interpreter loop

`eval_frame` runs a frame until it returns or yields. A call from Python
code to a Python function does not recurse natively: the loop switches to
the callee's frame and back, so Python recursion is bounded by the
recursion limit, not the native stack. A native function that calls Python
(a slot such as `__init__`, or `map`) starts a nested `eval_frame`; the
frame it starts at is marked as an entry frame, and returning from an
entry frame returns to the native caller.

The interpreter's registers live in one `Eval` value. Every instruction
keeps the value stack holding owned references only, so a failure at any
point can be unwound by releasing stack words.

An instruction that fails returns `PyErr` out of the dispatch function.
The loop around it then consults the exception table of the current
frame, as CPython does: with a handler, it trims the stack, pushes the
exception, and resumes at the handler; without one, it drops the frame and
repeats in the caller, until an entry frame is dropped and the failure
propagates to native code. Each frame the exception passes through adds a
traceback entry, except when an instruction re-raises.

## Exceptions being handled

`Thread.handled` is the exception the innermost running `except` block is
handling; it becomes the `__context__` of a new exception. A generator has
its own: resuming a generator pushes the caller's on a per-thread stack
and installs the generator's, and suspending swaps them back. A bare
`raise` and `sys.exc_info` look through that stack.

## Generators

A generator, coroutine or async generator owns a suspended frame.
`RETURN_GENERATOR` hands the running frame to a new generator object,
which is the result of the call. Sending pushes a value on the frame's
stack and runs it as an entry frame; a yield suspends the frame and
returns to the sender. A generator dropped while suspended is closed
first, so its `finally` blocks run.

## Imports

`__import__` is native. It resolves a relative name against
`__package__`, `__spec__.parent`, or `__name__`, then walks the dotted
name, loading each part that is not in `sys.modules`: a top-level name is
looked for among the modules the interpreter implements and then along
`sys.path`; a submodule along its parent's `__path__`. In each directory
a package wins over a module file, and directories without an `__init__`
add up to a namespace package. The order, the attributes a module
receives, and the messages are those of CPython's importlib.

A module's body runs from its compiled file, which CPython names
`__pycache__/NAME.cpython-312.pyc`, or from a `.pyc` standing in for the
source. A compiled file that
records its source's modification time and size must match both; a stale
or missing one is an ImportError, since there is no source compiler to
rebuild it. `__spec__` is a native `ModuleSpec`; its `_initializing` flag
is what lets a failed attribute or `from` import report a circular
import.

`sys.meta_path` and `sys.path_hooks` exist but are not consulted.

## Strings

A `str` stores code points in 1, 2, or 4 bytes each, the narrowest that
fits, so indexing is constant time and a lone surrogate needs no special
encoding. Every `str` is canonical, which lets equality and hashing work
on whole words. Interned strings are immortal and compare by address.
