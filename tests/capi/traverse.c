/* A static extension can select a primary base whose C representation
 * differs from the built-in providing its constructor, as NumPy does. */
#include <stdint.h>

typedef struct { uintptr_t slots[52]; } Type;
extern Type PyFloat_Type;
extern int PyType_Ready(Type *);
extern void *PyTuple_Pack(int64_t, ...);
extern void Py_IncRef(void *);

static Type base = {{[0] = 1, [3] = (uintptr_t)"probe.Base",
                     [4] = 16, [21] = 1 << 10}};
static Type scalar = {{[0] = 1, [3] = (uintptr_t)"probe.Scalar",
                       [4] = 24, [21] = 1 << 10}};

Type *scalar_type(void) {
    if (PyType_Ready(&base)) return 0;
    scalar.slots[32] = (uintptr_t)&base;  /* tp_base */
    scalar.slots[39] = PyFloat_Type.slots[39];  /* tp_new */
    scalar.slots[42] = (uintptr_t)PyTuple_Pack(2, &base, &PyFloat_Type);
    if (!scalar.slots[42] || PyType_Ready(&scalar)) return 0;
    Py_IncRef(&scalar);
    return &scalar;
}

extern void PyType_Modified(Type *);

void grow_base(void) {
    base.slots[4] = 64;
    PyType_Modified(&base);
}

extern void *PyType_GenericAlloc(Type *, intptr_t);
extern void *PyObject_Init(void *, Type *);
extern void Py_DecRef(void *);
extern void PyObject_Free(void *);

static void *cached;

static void save(void *obj) {
    cached = obj;
}

/* Cython keeps deallocated helper objects on a per-type free list. */
int reuse(void) {
    static Type helper = {{[0] = 1, [3] = (uintptr_t)"probe.Helper",
                           [4] = 16, [6] = (uintptr_t)save}};
    if (PyType_Ready(&helper)) return 0;
    void *obj = PyType_GenericAlloc(&helper, 0);
    if (!obj) return 0;
    Py_DecRef(obj);
    if (cached != obj) return 0;
    cached = 0;
    Py_DecRef(PyObject_Init(obj, &helper));
    if (cached != obj) return 0;
    PyObject_Free(cached);
    cached = 0;
    return 1;
}

extern void *PyObject_Malloc(uintptr_t);

static int released;

static void dispose(void *obj) {
    ++released;
    PyObject_Free(obj);
}

/* A native helper may never cross the Python boundary at all. */
int local_helper(void) {
    static Type type = {{[0] = 1, [3] = (uintptr_t)"probe.Local",
                         [4] = 16, [6] = (uintptr_t)dispose}};
    if (PyType_Ready(&type)) return 0;
    void *obj = PyObject_Malloc(16);
    if (!obj) return 0;
    Py_DecRef(PyObject_Init(obj, &type));
    return released;
}

extern void *PyTuple_New(int64_t);
extern void *PyObject_CallObject(void *, void *);

/* A native packer can reuse its private argument storage between calls. */
int repeated_call(void *fn, void *a, void *b) {
    void **args = PyTuple_New(1);
    if (!args) return -1;
    args[3] = a;
    void *first = PyObject_CallObject(fn, args);
    args[3] = b;
    void *second = first ? PyObject_CallObject(fn, args) : 0;
    Py_IncRef(b);
    Py_DecRef(args);
    if (first) Py_DecRef(first);
    if (second) Py_DecRef(second);
    return second ? 0 : -1;
}
