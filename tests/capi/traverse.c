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
