# C API design

How bpython runs extension modules that were compiled for CPython 3.12. The
target is binary compatibility: an unmodified `*.cpython-312-*.so` loads and
works. The [roadmap](roadmap.md) says which parts exist.

## What makes it hard

- Extensions read object memory directly. `Py_TYPE`, `PyTuple_GET_ITEM`,
  `PyUnicode_DATA`, `Py_INCREF` and others are macros compiled into them.
- bpython objects live in word memory, where no C pointer can go, and small
  ints are not objects at all.
- C code from 3.12 expects a GIL. bpython has none.

## Symbols

The Blood toolchain links no dynamic symbols into the executable. The shim
builds a small shared object in memory at the first use of the C API and loads
it with `RTLD_GLOBAL`. Its symbols are absolute (`SHN_ABS`), with the addresses
that functions and data have in the running program. Extensions bind to them
directly, and the scheme needs no code per architecture, no file and no linker
on the host. It needs glibc 2.28 or later.

The generated ELF object declares a read/write `PT_GNU_STACK` segment
without execute permission. Without this header, glibc on Ubuntu 26.04
can reject the object at `dlopen` because it assumes the object needs an
executable stack. `tests/test_c_extension.py` checks that loading an
extension leaves the main thread's stack permissions unchanged.

## Allocation traces

Extensions can call `PyTraceMalloc_Track` and `PyTraceMalloc_Untrack`.
Each domain has independent address keys, including addresses 0 and 1.
Tracking an existing key replaces its size and traceback. Both calls
return -2 when tracing is disabled. The VM allocator uses domain 0.
The [domain test](../tests/test_tracemalloc_domains.py) exercises the
ABI through `ctypes.pythonapi` on both interpreters.

## Twins

An object that C has seen has a *twin*: a C struct with CPython's layout.
Twin and object stay together until both die, so a borrowed reference is
valid exactly as long as in CPython.

The twin of an object is at the address that `id()` gives for it. The first
use of the C API in an interpreter maps memory for its whole heap at the base
of those addresses, and the system commits only the pages that twins touch. So
`PyObject *` and object convert into each other by arithmetic, without a
table, and `id(x)` is the pointer, as in CPython.

- **Room.** A twin may use as many bytes as the object has in word memory,
  and the word in front of the next object. That is enough for all structs
  that macros read, except for large ints and types, whose blocks have some
  words to spare for this. What has no fixed size, like the item array of a
  `list`, is allocated separately.
- **Address range.** The bases are far below the 16 TiB in which Linux places
  libraries, stacks and mapped memory at random, so the ranges are free in
  practice. If one is not, the first import of an extension fails with
  `ImportError`. Only addresses within the heap's size count as objects; any
  other is C memory, such as the struct of a number.
- **Heap size.** The main interpreter reserves up to 32 GiB each for word
  memory and C objects. Each reservation is capped at two thirds of host
  RAM and one third of the remaining address space. Subinterpreters start
  with at most 1 GiB of word memory. Large lists can still require separate
  allocations for their C item pointers and the snapshot used to reconcile
  changes made during callbacks.
- **Subinterpreters.** Each heap has a range of 32 GiB of its own. Static
  objects, such as `None` and the built-in types, are at the same place in all
  heaps. They have a range in common, and all interpreters see the same twins,
  as in CPython. The first interpreter that uses the C API makes them all.

An object has two counts. References from word memory count in the object,
and those from C in the twin's `ob_refcnt`, because `Py_INCREF` is a macro. One
more reference ties the two together:

- **While word memory refers to the object,** the extra reference is in the
  twin. So C code that drops its own references never gets to zero.
- **When the last reference from word memory goes** and C still has some, the
  extra one changes sides: the object keeps one that stands for all of C's.
  It stays an ordinary live object, for weak references too.
- **When C drops its last one then,** `Py_DECREF` calls `_Py_Dealloc`, and the
  object loses the extra one too. It dies unless word memory has taken a new
  reference meanwhile.
- **The cycle collector** adds the references from C to an object's count, and
  calls `tp_traverse` of extension types to find those that come from other
  objects.

Ints that are not heap objects get a twin per conversion. The twins of small
ints, `None`, `True` and `False` are immortal. When C borrows an int, the
twin lives until the C function that runs now returns.

Content follows the type:

| Type | Twin holds |
|------|------------|
| `str`, `bytes`, `float`, `int`, `complex` | a copy, made with the twin |
| `tuple` | twins of its items; C fills a new one |
| `list` | length and a separate array of item pointers |
| `dict` | item count and version tag for native lookup caches |
| type | a `PyTypeObject`, whose slots lead back into the interpreter |
| instance of an extension type | the only copy of its C fields |

C code fills a new `tuple` or `bytes` through macros, and the object copies the
content when C passes it on. C may also keep a tuple to itself, in a field of a
struct. The collector then reads the items from the twin.

C can read the list item array and fill empty slots in a new list with
`PyList_SET_ITEM`. Use the API functions to replace existing items.
`PyTuple_SetItem` takes ownership of its item,
including on failure. A capsule borrows its name until destruction, so the
caller must keep that string alive.

Extension-owned objects can live outside the mapped address ranges.
Each interpreter indexes these instances by their native address. The
word object keeps that address and a link in two extra words. Native
code and Python see one identity even when the extension allocates the
storage before calling `PyObject_Init`.

## Buffer consumers

`PyObject_GetBuffer` exports bytes through their twin and pins mutable
storage so writes reach existing aliases. A private reference in
`Py_buffer.internal` keeps the view, shape and strides alive when a consumer
moves the descriptor. Call `PyBuffer_Release` once per successful export.
Direct calls through native buffer slots remain unsupported.

## Calls

- **Into C.** As for `_ctypes`, C runs on a second stack of the thread. No C
  frame lies below running Blood code.
- **Out of C.** An API function that needs the interpreter stores its number
  and arguments and switches stacks. Functions that only read a twin stay in
  C. So do those with variable arguments, which take their arguments apart in
  C and call simpler functions.

## Modules

An init function returns either a definition or a module.

- **A definition** means multi-phase initialization. The interpreter makes the
  module, and may make any number of them.
- **A module** means single-phase initialization
  (`src/capi/single_phase.blood`). The process remembers the definition
  under the file and the full name, and uses it when the module is imported
  again. If the size of its state is -1, a new module gets a copy of the
  attributes that the first one had after its start. Otherwise the init
  function runs again.

The init function knows its module by the last part of the name only. So the
thread keeps the full name while the function runs, and `PyModule_Create2`
takes it from there.

`PyState_FindModule` finds the module that was last made from a definition.
That table belongs to the interpreter. The copy of the attributes is in
`m_copy` of the definition, as in CPython.

### More than one interpreter

An extension that supports a GIL per interpreter keeps nothing in static
variables. Others may, and an address from one interpreter means nothing in
another. So:

- Such an extension loads only in interpreters that share the GIL, unless
  their import check is off.
- The twins of an interpreter that loaded one stay mapped when it ends, so C
  code can still drop the references that it kept.
- A module with state size -1 whose `m_copy` belongs to a live interpreter
  fails to load in another with `ImportError`. CPython copies the attributes
  across.
- C code that passes an object of another interpreter to the API stops the
  process with a fatal error.

## Extension types

A type that C defines is a type object in word memory, plus the `PyTypeObject`
that C code reads and writes.

- **Types from a spec** (`src/capi/types.blood`) have a `PyHeapTypeObject` as
  their twin, with the method tables inside it. The twin owns copies of the
  doc and the members.
- **Static types** (`src/capi/static_types.blood`) lie in the data of the
  extension, not at the address of a twin. The type object keeps their address,
  which is also their `id()`. All interpreters share the struct, but each has a
  type object of its own for it. They make that from a copy of the struct as
  the extension wrote it, because the first one fills in inherited slots. Its
  `tp_dict`, `tp_bases` and `tp_mro` are those of the interpreter that called
  `PyType_Ready` last, and its twins stay mapped when it ends. Static types are
  immortal.
- **Instances** (`src/capi/instances.blood`) get as many words as their C
  struct has, or as the built-in base needs, whichever is more. The base has
  its fields in word memory and the extension has its own in the twin, so the
  two layouts never meet. The C fields stay until the object is freed, even
  while the twin has no valid head.
- **`__dict__` and weak references** are where all objects have them. The
  fields that a struct has for them stay NULL.
- **The end of an instance** is up to C: the interpreter calls `tp_dealloc`,
  and the memory goes when that calls `tp_free`. Both counts are 1 meanwhile,
  so references that come and go do not end the object again.

Slots connect both sides:

- **From the interpreter to C** (`src/capi/slots.blood`). The slot of a type
  object has the number of a native function or the address of a C function.
  Inheritance and slot wrappers treat both alike. The generated dispatch calls
  C for a number that is no native's, so natives pay nothing for it.
- **From C to the interpreter** (`src/capi/native_slots.blood`). There is one
  generated C function for each native function that a slot can have. So
  `PyList_Type.tp_init(self, ...)` in an override runs exactly the function of
  `list`, and equal slots have equal addresses. Extensions copy such addresses
  into their own types. There they turn back into natives.
- **`tp_traverse`** runs while the world stands still. It gets a visitor in C
  that notes the addresses, and the collector reads them afterwards. It never
  calls Python code. If C passes the visitor on to a native `tp_traverse`, no
  twins are made, since each would add a reference.

The structs of built-in types do not show everything: `tp_methods`,
`tp_members`, `tp_getset`, `tp_doc` and the buffer slots are NULL. More types
than in CPython have a `tp_clear`.

Method, member and getset descriptors keep the address of their C definition.
The type of the descriptor stays alive with it, and so does the definition.

## Threads

The first use of the C API turns a GIL on (`src/core/gil.blood`), like the
free-threaded build of CPython 3.13 does for extensions that do not say they
can do without. A thread holds it exactly as long as it is attached. So it
gives the lock up in `Py_BEGIN_ALLOW_THREADS`, wherever the interpreter detaches
a thread that may block, and at the eval breaker when another thread waits.
Programs that never use the C API never take it.

`PyGILState_Ensure` and `PyGILState_Release` support nested calls from
extensions and reattach a detached `ctypes` call until the outer release.
A foreign pthread still delegates each callback separately. It cannot
hold the interpreter lock across a sequence of calls.

`PyThreadState_SetAsyncExc` stores an exception class on the target
thread. The target consumes it at an evaluation checkpoint. A null
argument cancels an undelivered request.

An isolated interpreter has a GIL of its own. All others share one, since their
extensions may use the same static variables. A thread that waits for the
shared lock asks all of these interpreters for it, as it cannot tell which one
has it.

Turning it on for one module would not be enough: any thread may drop the last
reference to an object that C code also refers to, and must read the twin's
count for that.
