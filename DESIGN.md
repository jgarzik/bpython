# Design

Architecture, invariants, and trade-offs of bpython, a free-threaded Python
3.12 interpreter written in Blood. [doc/roadmap.md](doc/roadmap.md) tracks
remaining work; this document describes what exists today.

## Constraints that shape everything

- **Safe Blood core, isolated C11 FFI shims (direct-link vs `dlopen`).**
  The VM, compiler, allocator, garbage collector, and pure-compute modules
  use safe Blood with no `std.Unsafe`. Thin C11 shims in `src/ffi/` are
  classified into two categories:
  1. *Direct-linked permissive libraries* (`package.blood` `libs`):
     `libssl`/`libcrypto`, `libsqlite3`, `libexpat`, `libz`, `libbz2`,
     `liblzma`, `libncursesw`/`libpanelw`/`libtinfo`, `libm`, generated
     CJK multibyte codec tables, and POSIX syscalls not yet exposed by
     `std.sys` (`fcntl`, OS `mmap(2)`, `resource`, `posix` `*at`/fork/
     `posix_spawn*`/xattr/stat/uid/gid/sched/pty/eventfd/sendfile/exec
     ops, async-signal-safe `_posixsubprocess`, `pwd`/`grp`, `termios`,
     `syslog`, `locale`, `signal`, `time`, `_posixshmem`,
     `_multiprocessing` `SemLock`, and `AF_UNIX`/`SCM_RIGHTS` sockets).
  2. *Runtime-`dlopen` optional libraries* (`RTLD_LAZY | RTLD_LOCAL`, zero
     build-time header or link-time dependency): `libgdbm` (`_gdbm`),
     `libgdbm_compat` (`_dbm`), and `libreadline`/`libedit` (`readline`).
     If absent on a host, importing the module raises `ModuleNotFoundError`.
- **Free-threaded.** Several OS threads execute Python bytecode in parallel
  without a GIL. Shared heap storage lives in an atomic word array, and
  mutable objects synchronize with per-object locks.
- **Reference counting plus a cycle collector.** Objects are freed as soon
  as their last reference drops, matching CPython's deterministic finalizer
  semantics. Blood has no destructors, so references are managed explicitly
  with `defer`/`errdefer`.
- **CPython 3.12 is the specification.** Bytecode, `.pyc` format, stdlib
  (`stdlib/`), and observable behavior follow CPython 3.12.

## Word memory

Every Python-visible object lives in `World.mem`, one fixed array of atomic
64-bit words. An address is a word index; address `0` is `NULL`.

```text
  word 0        never used (NULL)
  1 .. 255      global variables (G_* in src/core/layout.blood)
  256 ..        static region: singletons, then built-in types
  HEAP_BASE ..  allocator-managed heap
```

Functions receive `w: World` as a shared borrow and read or write words
through relaxed atomic loads and stores (`ld`/`st`), which compile to plain
moves. Safe Blood allows concurrent mutation across threads only through
atomics and locks, which is why Python objects live in `World.mem` rather
than Blood structs.

Consequences:

- Object layouts are tables of word offsets. Typed accessors (`str_len`,
  `list_len`, `dict_len`) isolate offsets from callers.
- Bytes pack eight to a word. Code needing a `[u8]` copies via `bytes_out`
  or `bv_vec`.
- Built-in types and singletons sit at constant addresses, so exact type
  checks compile to immediate comparisons.

Per-thread state (`Thread`, `src/core/thread.blood`) is a linear Blood
struct owned exclusively by its OS thread: pending exception, recursion
counters, thread-local allocator freelists, held lock stack, deallocation
trash queue, and an owned `WorldOwner` (`Shared<World>`, reaper handle
slot, and signal-pump handle slot) used only on cold thread-spawn,
signal-pump, and `os.fork()` paths. Each OS thread enters
`Shared.with(owner.inner, { w => ... })` once at thread entry so every
hot-path `ld(w, at)` / `st(w, at, x)` operates directly on `w.mem` with
zero `Shared.with` overhead.

## Values

A Python value is one NaN-boxed 64-bit word (`Val`, `src/core/val.blood`):
a heap pointer is stored raw, a non-NaN IEEE 754 `f64` is offset by `2^48`,
and signed integers in `[-2^50, 2^50)` are immediates. A `NaN` carries
object identity and is heap-allocated.

Equal immediate bit patterns share identity: two separately constructed
equal floats, or ints outside CPython's cached range (-5..256), compare
`is` and `id()` equal, unlike CPython 3.12, where each construction is a
distinct object. This is a deliberate trade for immediate arithmetic.

## Objects

Every heap object starts with a three-word header:

| Word | Holds |
|------|-------|
| `OB_REF` | Reference count (`>= IMMORTAL_REF` marks an immortal object) |
| `OB_SHARED` | Per-object lock bit (`OBF_LOCKED`) and object flags (`OBF_*`) |
| `OB_TYPE` | Address of the type object |

Prefix words before the object address hold the allocation header and, when
requested by `TP_PRE`, cyclic-GC doubly linked list pointers (`PRE_GC`) and
the managed `__dict__` slot (`PRE_GC_DICT`). The allocation header sits at
`a - 1`, so `free_words` works without consulting the object's type.

## Reference counting and unlatching

Reference counting uses a single count word in `OB_REF`, switched on the
global `G_THREADED` flag:

- **Single-threaded (`G_THREADED == 0`):** `incref` and `decref` use plain
  relaxed loads and stores, and `obj_lock`/`obj_lock_leaf` return
  immediately without atomics.
- **Multi-threaded (`G_THREADED != 0`):** `incref` and `decref` use atomic
  `fetch_add` (`AcqRel`), and mutable containers synchronize via
  per-object spin-and-park locks in `OB_SHARED`.

`G_THREADED` latches to `1` before `_thread.start_new_thread` spawns a
dedicated OS thread via Blood `std.sys.Thread` (`G_LIVE_WORKERS += 1`
under `G_STW_LOCK`) and unlatches back to `0` at a main-thread
eval-breaker safepoint (`EB_UNLATCH`) once all worker threads have
finished their final decrefs, allocator flushes, and detach. A lazily
started background reaper thread (`bp-reaper`, blocking all signals)
joins finished linear `Thread<()>` handles promptly via an unbounded
channel, and a zero-fd futex-driven signal-pump thread (`bp-signal`,
also blocking all signals) bridges C signal deliveries into
`G_SIG_PENDING` / `EB_SIGNAL` and interrupts main-thread `Lock`/`RLock`
waits (PEP 475) via a dedicated `MAIN_LOCK_SEM` semaphore. On `os.fork()`,
parent reaper and signal-pump handles are detached into `orphaned` vectors
without touching parent channels or dead pthreads, so forked children
(including forks inside nested native callbacks) spawn threads freely.
Refcount underflow traps loudly in both modes.

Deallocation dispatches through `tp_dealloc`. Past `DEALLOC_DEPTH_MAX`,
freed addresses queue onto `Thread.trash` so deep object graphs unwind
iteratively without overflowing the native stack.

## Allocator and cycle collector

`src/core/alloc.blood` is a size-class allocator with per-thread free
stacks and per-thread bump regions carved from `G_HEAP_TOP`. When
multi-threaded, oversized per-thread free stacks spill back to
`G_GLOBAL_FREE`, and exiting workers flush all cached blocks and unused
bump extents via `alloc_flush_thread`. Block headers carry a live/free
state tag so double frees abort immediately.

`src/core/gc.blood` and `src/vm/gcmod.blood` implement a three-generation
mark-and-sweep cycle collector modeled on CPython's `gc` module:

- Under multi-threading, `stw_enter` arms `EB_STOP_WORLD` in
  `G_EVAL_BREAKER` and waits for all attached threads to park at
  safepoints (`stw_poll`); blocking operations (`time.sleep`, lock waits,
  I/O waits, `SimpleQueue.get`) detach with `thread_detach` beforehand.
  Word locks (`_thread.LockType`/`RLock`) park waiters in an `O(1)`
  circular doubly-linked FIFO queue to prevent starvation under heavy
  contention.
- Unreachable cycles run PEP 442 finalizers (`__del__`), clear weakrefs,
  and break cycles via `tp_clear`. Small tuples (lengths `1..=20`, capped
  per size) recycle through a single-threaded free list drained on
  generation-2 GC, matching CPython's GC scheduling behavior.
- Managed `__dict__` slots use a three-state `G_DICT_REASSIGNED` barrier
  (`0` never reassigned -> `1` transitioning -> `2` barrier complete via
  STW) so lock-free `__dict__` reads remain sound under multi-threading.

## Native functions and code generation

Blood function values cannot carry `needs` or `fails` rows, so native
dispatch tables cannot be arrays of function pointers. Instead, every
native function receives a numeric id and `tools/gen.py` generates one
`match` dispatcher per signature class (`call_unary`, `call_binary`,
`call_meth`, ...) from `// @...` annotations in `src/`. Type slots and
built-in function objects store numeric ids.

`tools/gen.py` inspects each native signature and emits `?` only when the
target declares `fails`. The same generator emits `src/gen/types.blood`
from `tools/types.txt` and `src/gen/names.blood` from `tools/names.txt`
plus scanned `S_`/`SD_` name tokens.

## Source compiler (`src/comp/`)

bpython includes a complete Python 3.12 compiler in safe Blood:

- **Lexer (`lex.blood`, `tokenize_mod.blood`):** UTF-8 / PEP 263 encoding
  cookies, indentation stacks, PEP 701 arbitrary f-strings,
  `PyCF_TYPE_COMMENTS`, and native `_tokenize`.
- **Parser and AST (`parse.blood`, `ast.blood`, `pyast.blood`):** arena-
  allocated AST nodes (`u32` ids), bidirectional conversion to Python
  `_ast` objects, and full Python 3.12 grammar (pattern matching,
  `except*`, PEP 695 type parameters).
- **Symtable (`symtable.blood`, `symtable_mod.blood`):** lexical scope
  analysis, cell/free closure classification, PEP 709 comprehension
  inlining, PEP 695 annotation/type-param scopes, and native `_symtable`.
- **Emitter (`compile.blood`, `emit.blood`):** CPython 3.12 bytecode,
  PEP 626 location tables, exception tables, and `CodeType` objects.

`compile()`, `eval()`, `exec()`, direct `.py` execution, and the native
interactive REPL (`src/vm/repl.blood`) all drive this pipeline.

## FFI layer (`src/ffi/`)

System C libraries and POSIX syscalls unavailable in `std.sys` sit behind
isolated C11 shims in `src/ffi/`, declared in `package.blood` (`Ffi` /
`Link`) and exposed to Blood through `extern service` hosts bundled in
`bundle Sys`:

| Shim | Service host | Purpose |
|------|--------------|---------|
| `fcntl_shim.c` | `FcntlHost` | `fcntl`, `ioctl`, `flock`, `resource` (`prlimit`), POSIX fd/process/affinity ops, `signal` timers, waits, and masks |
| `posix_ext_shim.c` | `PosixExtHost` | `pwd`/`grp`, `termios`, `syslog`, `locale`, `posix` `*at`/fork/`posix_spawn*`/xattr/statvfs/chown/sched/pty/eventfd/sendfile/exec ops, async-signal-safe `_posixsubprocess`, OS `mmap(2)`, `_posixshmem`, `_multiprocessing` POSIX semaphores, `time` POSIX clocks/`tzset`, `AF_UNIX`/`SCM_RIGHTS`/in-place `connect(2)`, and `libm` special functions |
| `cjk_codecs_shim.c` | `CjkRaw` | `_multibytecodec` and `_codecs_{cn,hk,iso2022,jp,kr,tw}` state machines over generated `cjk_tables.h` |
| `zlib_shim.c` | `ZlibHost` | `libz` streaming compression, decompression, and CRC32/Adler-32 |
| `bz2_shim.c` | `Bz2Host` | `libbz2` streaming compression |
| `lzma_shim.c` | `LzmaHost` | `liblzma` streaming compression |
| `hashlib_shim.c` | `HashlibHost` | OpenSSL 3 `libcrypto` digests, XOF, HMAC, PBKDF2, scrypt, and constant-time compare |
| `expat_shim.c` | `ExpatHost` | `libexpat` XML parser with pthread callback bridge |
| `sqlite3_shim.c` | `SqlHost` | `libsqlite3` DB-API 2.0 and callback bridge |
| `ssl_shim.c` | `SslHost` | OpenSSL 3 `libssl`/`libcrypto` TLS sockets and certs |
| `curses_shim.c` | `CursesHost` | `libncursesw`/`libpanelw` terminal and panel UI (`_curses`, `_curses_panel`) |
| `dlopen_dbm_shim.c` | `DbmHost` | Runtime `dlopen` bridge to `libgdbm` (`_gdbm`) and `libgdbm_compat` (`_dbm`) |
| `dlopen_readline_shim.c` | `ReadlineHost` | Runtime `dlopen` bridge to `libreadline`/`libedit` (`readline` + `input()` PTY hook) |

Every C11 shim compiles cleanly under `-std=c11 -Wall -Wextra -Wpedantic
-Werror` (with and without `-funsigned-char`).

## Types, calls, and errors

A type object is a fixed block of words holding identity metadata and
numeric slot ids (`tp_repr`, `nb_add`, `sq_item`, ...). Static types live
at constant addresses in the static region; heap types inherit slots along
their C3 MRO (`src/pyo/typeslots.blood`). Direct subclasses are tracked in
`TP_SUBCLASSES` under `G_SUBCLASS_LOCK`, and live snapshots take references
with `try_incref` so dying classes cannot be resurrected.

Every exception instance shares one fixed layout (`EXC_WORDS`), allowing
arbitrary multiple inheritance among exception classes. Runtime functions
that can raise declare `fails { PyErr }`; `Thread.exc` holds the active
exception object and callers propagate with `?`.

Calls pass `Args` (positional base word address, positional count, and
keyword tuple). Native callbacks into Python build arguments on a
per-thread argument stack. Native recursion is bounded in
`Thread.native_depth` to raise `RecursionError` before exhausting the OS
stack.

## Code, frames, and the eval loop

Code objects store CPython 3.12 bytecode alongside a predecoded word array
(`CODE_INSTR`) with `EXTENDED_ARG` folded in and trailing `OP_CACHE`
padding, preserving CPython instruction offsets for jumps, exception
tables, location tables, and `f_lasti`.

When single-threaded (`G_THREADED == 0`), the VM populates versioned inline
caches directly inside `CODE_INSTR`'s CPython `CACHE` slots for
`LOAD_GLOBAL`, `LOAD_ATTR` (instance dict slots and bound methods), and
`STORE_ATTR`, plus a lazy per-`Code` `CODE_NAME_CACHE` for module-level
`LOAD_NAME` and `STORE_NAME`. Cache entries validate globally unique
monotonic `DICT_VERSION` and `TP_VERSION` tags; structural dict mutations
bump `DICT_VERSION`, type/MRO changes invalidate `TP_VERSION` across
subclasses (`type_modified`), and types with custom metaclass `mro()`
overrides carry `TPF_NO_VERSION` so they never cache. Under multi-threading
(`G_THREADED != 0`), inline caches are bypassed and all lookups take
per-object locks.

`eval_frame` (`src/vm/eval.blood`) executes Python-to-Python calls without
native recursion by switching frames inside the loop. Simple positional
calls move ownership of arguments directly into a recycled frame block from
the thread's `frame_pool` (`frame_enter_fast` / `frame_finish`), avoiding
heap churn and redundant `incref`/`decref` traffic. Cold hooks
(`sys.monitoring`, `sys.settrace`, `_tracemalloc`) and slow paths are
outlined with `@cold` so the hot dispatch loop stays compact, with inline
fast paths for immediate-int/float arithmetic, fused compare-jump,
built-in calls, formatting, and generator `sum()` loops. Native-to-Python
callbacks start an entry frame (capped at `EVAL_NATIVE_MAX` nested native
entries to raise `RecursionError` before exhausting the OS stack);
returning or unwinding past an entry frame returns to native code. On
failure, `eval_frame` consults the frame's exception table, records
traceback entries, and checks `G_EVAL_BREAKER` for signals (`EB_SIGNAL`),
GC (`EB_GC`), STW pauses (`EB_STOP_WORLD`), and single-thread unlatching
(`EB_UNLATCH`). Native observability and async modules (`_asyncio`,
`sys.monitoring`, `_lsprof`, `_tracemalloc`, `faulthandler`,
`_collections.OrderedDict`) integrate directly with frames, GC, and
allocation hooks.

Generators, coroutines, and async generators own a suspended heap frame
and swap `Thread.handled` across resume/suspend boundaries.

## Imports and strings

At startup (`src/vm/import.blood`, `src/main.blood`), bpython executes
CPython's unmodified `importlib._bootstrap`,
`importlib._bootstrap_external`, and `site` (unless `-S` is passed) to
populate `sys.meta_path`, `sys.path_hooks`, and standard `ModuleSpec`
machinery, with PEP 578 `sys.audit` hooks active across startup, imports,
compilation, and runtime events. Both `.py` source files (compiled by
`src/comp/`) and up-to-date `__pycache__/*.cpython-312.pyc` files are
supported.

Strings (`src/pyo/str*.blood`) use canonical 1-, 2-, or 4-byte code-point
arrays so indexing is `O(1)` and lone surrogates require no special
encoding. Interned strings are immortal and compare by address.
