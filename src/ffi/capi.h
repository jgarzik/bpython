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

typedef struct {
    double real;
    double imag;
} Py_complex;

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
    void *dealloc, *vectorcall_offset, *getattr, *setattr;
    void **as_async;
    void *repr;
    void **as_number, **as_sequence, **as_mapping;
    void *hash, *call, *str, *getattro, *setattro;
    void **as_buffer;
    uint64_t flags;
    void *more[16];
    PyObject *(*alloc)(PyObject *type, Py_ssize_t items);
    void *new;
    void (*free)(void *v);
    void *is_gc;
    void *rest[10];
};

/* A type on the heap has its method tables behind the type itself. */
struct heap_type {
    struct type type;
    void *async[4], *number[36], *mapping[3], *sequence[10], *buffer[2];
};

_Static_assert(offsetof(struct type, name) == 24, "tp_name");
_Static_assert(offsetof(struct type, as_buffer) == 160, "tp_as_buffer");
_Static_assert(offsetof(struct type, flags) == 168, "tp_flags");
_Static_assert(offsetof(struct type, alloc) == 304, "tp_alloc");
_Static_assert(offsetof(struct type, free) == 320, "tp_free");
_Static_assert(offsetof(struct type, is_gc) == 328, "tp_is_gc");
_Static_assert(sizeof(struct type) == 416, "PyTypeObject");
_Static_assert(offsetof(struct heap_type, buffer) == 840, "as_buffer");

struct tuple {
    PyObject head;
    Py_ssize_t size;
    PyObject *items[];
};

/* A str. The state has the size of a character from bit 2 on. Behind that is
 * whether the characters follow the struct, and whether they are ASCII. */
struct text {
    PyObject head;
    Py_ssize_t length, hash;
    uint32_t state;
    /* only without ASCII */
    Py_ssize_t utf8_length;
    char *utf8;
    void *data;     /* only if the characters are elsewhere */
};

#define CAPI_TEXT_COMPACT (1u << 5)
#define CAPI_TEXT_ASCII (1u << 6)

_Static_assert(offsetof(struct text, utf8_length) == 40, "ASCII data");
_Static_assert(offsetof(struct text, data) == 56, "compact data");

static inline unsigned capi_text_kind(const struct text *s) {
    return s->state >> 2 & 7;
}

static inline int capi_text_is_ascii(const struct text *s) {
    return (s->state & CAPI_TEXT_ASCII) != 0;
}

static inline const void *capi_text_data(const struct text *s) {
    if ((s->state & CAPI_TEXT_COMPACT) == 0) { return s->data; }
    return capi_text_is_ascii(s) ? (const void *)&s->utf8_length : &s->data;
}

/* What Argument Clinic makes for a function with keyword arguments. */
struct capi_parser {
    int initialized;
    const char *format;
    const char *const *keywords;    /* ends with NULL */
    const char *function, *message;
    int unnamed, least, most;
    PyObject *names;
    struct capi_parser *next;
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

#define CAPI_TYPE_READY (1ul << 12)
#define CAPI_FLAG_LONG (1ul << 24)
#define CAPI_FLAG_TUPLE (1ul << 26)
#define CAPI_FLAG_BYTES (1ul << 27)
#define CAPI_FLAG_STR (1ul << 28)

static inline int capi_is(const PyObject *v, uint64_t flag) {
    return (v->type->flags & flag) != 0;
}

/* The count of an object that never dies. */
#define CAPI_IMMORTAL 0xffffffffu

/* None, once the C API is in use. */
extern PyObject *capi_none;

/* Whether `p` is a twin, as against other C memory. */
int capi_in_heap(const void *p);

/* Runs API function `id` in the interpreter. */
uint64_t capi_call(uint32_t id, const uint64_t *args);

#include "capi_functions.h"

#endif
