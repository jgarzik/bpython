/* What the C files of the C API share: the parts of CPython 3.12's object
 * layout that they use, and the functions that extension modules call.
 *
 * A function that extensions know as `PyList_Append` is `capi_PyList_Append`
 * here. tools/gen_capi.py makes capi_functions.h and capi_stubs_shim.c. */
#ifndef BPYTHON_CAPI_H
#define BPYTHON_CAPI_H

#include <stdarg.h>
#include <stddef.h>
#include <stdint.h>

typedef struct object PyObject;
typedef struct type PyTypeObject;
typedef int64_t Py_ssize_t;

/* Nanoseconds. */
typedef int64_t _PyTime_t;

/* What time.get_clock_info() tells. */
typedef struct {
    const char *implementation;
    int monotonic;
    int adjustable;
    double resolution;
} _Py_clock_info_t;

struct object {
    uint64_t refs;
    PyTypeObject *type;
};

struct type {
    PyObject head;
    Py_ssize_t size;
    const char *name;
    Py_ssize_t basic_size, item_size;
    void *slots[15];
    uint64_t flags;
};

_Static_assert(offsetof(struct type, name) == 24, "tp_name");
_Static_assert(offsetof(struct type, flags) == 168, "tp_flags");

struct tuple {
    PyObject head;
    Py_ssize_t size;
    PyObject *items[];
};

/* An int with 30 bits in a digit. The tag has the number of digits above
 * three bits, of which the lower two are the sign: 0 for a positive number,
 * 1 for zero, 2 for a negative one. */
struct number {
    PyObject head;
    uint64_t tag;
    uint32_t digits[2];
};

struct real {
    PyObject head;
    double value;
};

#define CAPI_FLAG_LONG (1ul << 24)
#define CAPI_FLAG_TUPLE (1ul << 26)
#define CAPI_FLAG_STR (1ul << 28)

static inline int capi_is(const PyObject *v, uint64_t flag) {
    return (v->type->flags & flag) != 0;
}

/* The count of an object that never dies. */
#define CAPI_IMMORTAL 0xffffffffu

/* None, once the C API is in use. */
extern PyObject *capi_none;

/* Runs API function `id` in the interpreter. */
uint64_t capi_call(uint32_t id, const uint64_t *args);

#include "capi_functions.h"

#endif
