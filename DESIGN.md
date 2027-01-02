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
     `libssl`/`libcrypto`, `libsqlite3`, `libexpat`, `libffi`, `libz`,
     `libbz2`, `liblzma`, `libncursesw`/`libpanelw`/`libtinfo`, `libm`,
     generated CJK multibyte codec tables, and POSIX syscalls not yet exposed by
     `std.sys` (`fcntl`, OS `mmap(2)`, `resource`, `posix` `*at`/fork/
     `posix_spawn*`/xattr/stat/uid/gid/sched/pty/eventfd/sendfile/exec
     ops, async-signal-safe `_posixsubprocess`, `pwd`/`grp`, `termios`,
     `syslog`, `locale`, `signal`, `time`, `_posixshmem`,
     `_multiprocessing` `SemLock`, and sockets of every family).
  2. *Runtime-`dlopen` optional libraries* (`RTLD_LAZY | RTLD_LOCAL`, zero
     build-time header or link-time dependency): `libgdbm` (`_gdbm`),
     `libgdbm_compat` (`_dbm`), and `libreadline`/`libedit` (`readline`).
     If absent on a host, importing the module raises `ModuleNotFoundError`.
- **Free-threaded.** Several OS threads execute Python bytecode in parallel
  without a GIL. Shared heap storage lives in an atomic word array, and
  mutable objects synchronize with per-object locks. The first use of the C
  API turns a GIL on, since extension modules depend on it.
- **Reference counting plus a cycle collector.** Objects are freed as soon
  as their last reference drops, matching CPython's deterministic finalizer
  semantics. Blood has no destructors, so references are managed explicitly
  with `defer`/`errdefer`.
- **CPython 3.12 is the specification.** Bytecode, `.pyc` format, stdlib
  (`stdlib/`), and observable behavior follow CPython 3.12.

## Word memory

Every Python-visible object lives in `World.mem`, one fixed array of atomic
64-bit words. An address is a word index; address `0` is `NULL`.

Word 0 is `NULL`. Low addresses hold global variables (`G_*` in
`src/core/layout.blood`) and the static region of singletons and
built-in types; the allocator-managed heap follows. Functions
receive `w: World` as a shared borrow and read or write words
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
counters, thread-local allocator freelists, held lock stack, and a
deallocation trash queue. Each OS thread enters `Shared.with` once at
thread entry, so hot-path `ld`/`st` operate directly on `w.mem`.

## Subinterpreters

An interpreter is a `World` of its own (`src/vm/interp.blood`). Isolation
follows from the word memory: an address means nothing in another heap, so no
object can leak, and interpreters share no lock while they run. The exception
is a GIL for those that load extension modules without being isolated
([doc/c-api.md](doc/c-api.md)).

What belongs to the process is in `ProcState`: the start configuration, and
behind one mutex the table of interpreters and the channels
(`src/vm/channels.blood`). It holds no Python values. Two rules keep it safe:

- No Python code runs while the table is locked.
- A value crosses as `Shareable`, a plain Blood copy. The receiver makes a
  new object from it.

The main `Thread` of an idle interpreter is parked in the table. To run a
script, an OS thread detaches from its own heap and continues as the parked
`Thread`, on the same native stack, so recursion limits hold across the
border. A second caller finds the table entry marked as running and gets
"interpreter already running".

An interpreter that ends joins its threads first. If daemon threads remain,
its heap stays mapped, since they may still use it. The ids of objects come
from a range of addresses per interpreter, so no two live objects have the same
one. Signals and the limits of
fork, exec and imports are tied to the interpreter id (`G_INTERP_ID`) and to
flags (`G_INTERP_LIMITS`) in each heap.

## Values

A Python value occupies one NaN-boxed 64-bit word (`Val` in
`src/core/val.blood`). Heap pointers are raw addresses. The usual
representations for non-NaN floats and signed integers in
`[-2^50, 2^50)` are immediate values. The float encoding adds `2^48`
to the IEEE 754 bits. A NaN always has a heap object.

Equal immediate bit patterns share identity. Ordinary arithmetic can
therefore return equal values with the same `id()` where CPython creates
distinct objects. The marshal reader allocates separate objects for
independently encoded floats and integers outside CPython's cached
range of -5 through 256. Backreferences preserve sharing. Code constants
keep their usual immediate representation for bytecode execution.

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

`G_THREADED` latches to `1` when `_thread.start_new_thread` spawns a
dedicated OS thread via Blood `std.sys.Thread`, and unlatches back to
`0` at an eval-breaker safepoint once all workers have finished their
final decrefs and detach. Background reaper and signal-pump threads
join finished workers and bridge C signals into the eval breaker
(PEP 475); `os.fork()` detaches their handles so children spawn threads
freely. Refcount underflow traps loudly in both modes.

Deallocation dispatches through `tp_dealloc`. Past `DEALLOC_DEPTH_MAX`,
freed addresses queue onto `Thread.trash` so deep object graphs unwind
iteratively without overflowing the native stack.

## Allocator and cycle collector

`src/core/alloc.blood` is a size-class allocator with per-thread free
stacks and per-thread bump regions carved from `G_HEAP_TOP`. Each free
stack spills half its blocks to `G_GLOBAL_FREE` at 4,096 entries.
Multi-threaded operation uses lower thresholds to share blocks sooner.
Exiting workers flush all cached blocks and unused bump extents via
`alloc_flush_thread`. Block headers carry a live/free
state tag so double frees abort immediately. Unused bump extents in
`G_BUMP_FREE` can be reused across threads. The allocator does not
unmap committed pages when it frees blocks.

`src/core/gc.blood` and `src/vm/gcmod.blood` implement a three-generation
mark-and-sweep cycle collector modeled on CPython's `gc` module:

- Under multi-threading, `stw_enter` arms `EB_STOP_WORLD` in
  `G_EVAL_BREAKER` and waits for all attached threads to park at
  safepoints (`stw_poll`); blocking operations (`time.sleep`, lock waits,
  I/O waits, `SimpleQueue.get`) detach with `thread_detach` beforehand.
  Word locks (`_thread.LockType`/`RLock`) park waiters in an `O(1)`
  circular doubly-linked FIFO queue to prevent starvation under heavy
  contention.
- While threads are parked, the collector borrows the two GC links on
  each container. The forward link preserves collection order and its
  high bit marks candidates. The backward link holds the trial reference
  count, then links reachable objects into a work stack. The collector
  restores the rings before callbacks and repeats the scan after
  finalizers to account for resurrection.
- Unreachable cycles run PEP 442 finalizers (`__del__`), clear weakrefs,
  and break cycles via `tp_clear`. Small tuples (lengths `1..=20`, capped
  per size) recycle through a single-threaded free list drained on
  generation-2 GC, matching CPython's GC scheduling behavior.
- Managed `__dict__` slots use a `G_DICT_REASSIGNED` barrier so
  lock-free `__dict__` reads remain sound under multi-threading.

Object, leaf and spin locks return linear guards. Each path consumes
the guard once when releasing the lock. The `detached` helper pairs
detachment with reattachment around blocking host calls.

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
plus scanned `S_`/`SD_` name tokens. Two more tables shape what a static
type's `__dict__` shows: `tools/members.txt` lists its member
descriptors, and `tools/own_slots.txt` the slots it declares although its
base has the same ones.

## Source compiler (`src/comp/`)

bpython includes a complete Python 3.12 compiler in safe Blood:

- **Lexer (`lex.blood`, `tokenize_mod.blood`):** UTF-8 / PEP 263 encoding
  cookies, indentation stacks, PEP 701 arbitrary f-strings,
  `PyCF_TYPE_COMMENTS`, and native `_tokenize`.
- **Parser and AST (`parse.blood`, `ast.blood`, `pyast.blood`):** arena-
  allocated nodes use typed IDs. Optional expressions use `Option<ExprId>`.
  Dictionaries and keyword-only arguments keep one slot per key or
  default, including omitted entries. Conversion to and from Python
  `_ast` objects preserves those positions. For malformed input, validation
  checks the parent before reporting an invalid list element.
- **Symtable (`symtable.blood`, `symtable_mod.blood`):** lexical scope
  analysis, cell/free closure classification, PEP 709 comprehension
  inlining, PEP 695 annotation/type-param scopes, and native `_symtable`.
- **Emitter (`compile.blood`, `emit.blood`):** CPython 3.12 bytecode,
  PEP 626 location tables, exception tables, and `CodeType` objects.
  A tuple immediately unpacked into two or three targets can become
  one `SWAP` when the arities match and both instructions share a basic
  block and exception region. The stores retain their original order.

`compile()`, `eval()`, `exec()`, direct `.py` execution, and the native
interactive REPL (`src/vm/repl.blood`) all drive this pipeline.

## FFI layer (`src/ffi/`)

System C libraries and POSIX syscalls unavailable in `std.sys` sit behind
isolated C11 shims in `src/ffi/`, declared in `package.blood` (`Ffi` /
`Link`) and exposed to Blood through `extern service` hosts bundled in
`bundle Sys`. The bundle also holds `std.os.Libc`, which `std.os.from_raw`
needs to take over a descriptor that Python code names by number:

| Shim | Service host | Purpose |
|------|--------------|---------|
| `fcntl_shim.c` | `FcntlHost` | `fcntl`, `ioctl`, `flock`, `resource` (`prlimit`), POSIX fd/process/affinity ops, `signal` timers, waits, and masks |
| `posix_ext_shim.c` | `PosixExtHost` | `pwd`/`grp`, `termios`, `syslog`, `locale`, `posix` `*at`/fork/`posix_spawn*`/xattr/statvfs/chown/sched/pty/eventfd/sendfile/exec ops, async-signal-safe `_posixsubprocess`, OS `mmap(2)`, `_posixshmem`, `_multiprocessing` POSIX semaphores, `time` POSIX clocks/`tzset`, `AF_UNIX`/`SCM_RIGHTS`/in-place `connect(2)`, and `libm` special functions |
| `cjk_codecs_shim.c` | `CjkRaw` | `_multibytecodec` and `_codecs_{cn,hk,iso2022,jp,kr,tw}` state machines over generated `cjk_tables.h` |
| `zlib_shim.c` | `ZlibHost` | `libz` streaming compression, decompression, and CRC32/Adler-32 |
| `bz2_shim.c` | `Bz2Host` | `libbz2` streaming compression |
| `lzma_shim.c` | `LzmaHost` | `liblzma` streaming compression |
| `hashlib_shim.c` | `HashlibHost` | OpenSSL 3 `libcrypto` digests, XOF, HMAC, PBKDF2, scrypt, and constant-time compare |
| `credentials_shim.c` | `CredentialsHost` | `crypt_r` from a `dlopen`ed libcrypt, and the shadow password database |
| `nis_shim.c` | `NisHost` | Yellow Pages lookups from a `dlopen`ed libnsl |
| `socket_shim.c` | `SocketHost` | `_socket`: name lookups of the C library, and calls with `sockaddr` bytes of any family |
| `ctypes_shim.c` | `CtypesHost` | `libffi` calls and closures, `dlopen`, and C memory for `_ctypes` |
| `capi_*.c` | `CapiHost` | The C API for extension modules: symbols, stubs, argument parsing, and clocks ([design](doc/c-api.md)) |
| `expat_shim.c` | `ExpatHost` | `libexpat` XML parser with pthread callback bridge |
| `sqlite3_shim.c` | `SqlHost` | `libsqlite3` DB-API 2.0 and callback bridge |
| `ssl_shim.c` | `SslHost` | OpenSSL 3 `libssl`/`libcrypto` TLS sockets and certs |
| `curses_shim.c` | `CursesHost` | `libncursesw`/`libpanelw` terminal and panel UI (`_curses`, `_curses_panel`) |
| `dlopen_dbm_shim.c` | `DbmHost` | Runtime `dlopen` bridge to `libgdbm` (`_gdbm`) and `libgdbm_compat` (`_dbm`) |
| `dlopen_readline_shim.c` | `ReadlineHost` | Runtime `dlopen` bridge to `libreadline`/`libedit` (`readline` + `input()` PTY hook) |

Every C11 shim compiles cleanly under `-std=c11 -Wall -Wextra -Wpedantic
-Werror` (with and without `-funsigned-char`).

## Foreign functions (`src/modules/ctypes_*.blood`)

`_ctypes` calls C through `libffi`. C code cannot see the interpreter's
word memory, so a C instance keeps its value in memory that the shim
allocates, and holds the address.

- **Calls.** Once a program has made a callback, a foreign call runs on a
  second stack of the same thread. When C calls back, the shim switches to
  the interpreter's stack, which runs the Python function, and then resumes
  C. No C frame ever lies below running Blood code. The switch is a few
  lines of assembly for x86-64 and arm64.
- **Callbacks from other threads.** A thread that Python did not start has
  no interpreter stack to switch to. The shim queues its callback and lets
  it wait. A helper thread takes the queue and starts an interpreter thread
  for each callback. The interpreter stays in multi-threaded mode while any
  callback exists, because C may use it from any thread at any time.
- **Shared buffers.** `from_buffer` needs a C address for the content of a
  `bytearray`, an `array` or a `BytesIO`. The first such call stops all
  threads, moves the content to C memory for good, and updates the
  memoryviews that already refer to it.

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

When single-threaded, the VM populates versioned inline caches inside
`CODE_INSTR`'s CPython `CACHE` slots for `LOAD_GLOBAL`, `LOAD_ATTR`,
and `STORE_ATTR`. Cache entries validate monotonic `DICT_VERSION` and
`TP_VERSION` tags, bumped on structural dict mutations and type/MRO
changes. Under multi-threading, inline caches are bypassed and lookups
take per-object locks.

The interpreter can combine adjacent local and constant loads with
immediate integer arithmetic or a nonnegative index into an exact list.
On overflow or a lookup miss, it leaves owned operands on the stack for
the ordinary handler. For an integer update such as `self.n += delta`,
both attribute caches must authorize the same name and type. The store
cache must match the instance dictionary version. The VM checks these
conditions before changing the stack or storing the result. The list and
attribute shortcuts require single-threaded execution. Tracing and
monitoring retain individual instruction boundaries.

`eval_frame` switches frames inside the dispatch loop for Python calls.
The positional binder reads eligibility from the function's current code
object and takes missing trailing arguments from the current defaults.
Replacing `__code__` or `__defaults__` therefore affects the next call.

A function with one positional parameter can start with a comparison
against an immediate integer. The code object caches the constant. After
checking the recursion limit, the VM can evaluate the guard for an
immediate integer argument and return that argument or a constant
without allocating a frame. Otherwise it enters the selected branch
with an empty stack. Hooks, concurrent execution or pending work require
ordinary dispatch. The VM checks pending work again after allocation.

Cold hooks and slow paths use `@cold`. Keeping opcode handlers out of
line limits the size of the dispatch loop, as measured in the
[interpreter experiments](doc/experiments.md).

Native-to-Python callbacks start an entry frame, capped to raise
`RecursionError` before exhausting the OS stack. On failure,
`eval_frame` consults the frame's exception table, records traceback
entries, and checks `G_EVAL_BREAKER` for signals, GC, STW pauses, and
single-thread unlatching.

Generators, coroutines, and async generators own a suspended heap frame
and swap `Thread.handled` across resume/suspend boundaries.

## Imports and strings

At startup (`src/vm/import.blood`, `src/main.blood`), bpython executes
CPython's unmodified `importlib._bootstrap`,
`importlib._bootstrap_external`, and `site` (unless `-S` is passed) to
populate `sys.meta_path`, `sys.path_hooks`, and standard `ModuleSpec`
machinery, with PEP 578 `sys.audit` hooks active across startup, imports,
compilation, and runtime events. Both `.py` source files (compiled by
`src/comp/`) and up-to-date `__pycache__/*.bpython-2-312.pyc` files are
supported.

`tools/gen.py` compiles frozen modules from the vendored sources.
The generated registry supplies the names, package flags and marshalled
code for `_imp` and the three `_PyImport_Frozen*` tables. The C API
copies the entries into process-owned storage when an extension first
needs them. The per-interpreter `-X frozen_modules=off` setting hides
the standard library and test entries from imports. The bootstrap
modules remain available.

Strings (`src/pyo/str*.blood`) use canonical 1-, 2-, or 4-byte code-point
arrays so indexing is `O(1)` and lone surrogates require no special
encoding. Interned strings are immortal and compare by address.
