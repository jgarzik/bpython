#include <stdint.h>

typedef struct { uintptr_t slots[52]; } Type;
extern Type PyUnicode_Type;
extern int PyType_Ready(Type *);
extern void *PyTuple_Pack(int64_t, ...);
extern void Py_IncRef(void *);
extern void *PyLong_FromLong(long);

static void *multiply(void *a, void *b) {
    (void)a;
    (void)b;
    return PyLong_FromLong(42);
}

static uintptr_t number[38] = {[2] = (uintptr_t)multiply};
static Type mixin = {{[0] = 1, [3] = (uintptr_t)"native.Mixin",
                      [4] = 16, [12] = (uintptr_t)number, [21] = 1 << 10}};
static Type text = {{[0] = 1, [3] = (uintptr_t)"native.Text",
                     [4] = 80, [21] = 1 << 10}};

Type *make_text(void) {
    if (PyType_Ready(&mixin)) return 0;
    text.slots[32] = (uintptr_t)&PyUnicode_Type;
    text.slots[42] = (uintptr_t)PyTuple_Pack(2, &PyUnicode_Type, &mixin);
    if (!text.slots[42] || PyType_Ready(&text)) return 0;
    Py_IncRef(&text);
    return &text;
}
