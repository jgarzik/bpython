/* The C functions that C code finds in the slots of built-in types and of
 * Python classes. Each runs one native function of the interpreter.
 * tools/gen_capi.py makes capi_slots_shim.c, where a macro for the class of the
 * slot defines the function `s<number>`. */
#ifndef BPYTHON_CAPI_SLOTS_H
#define BPYTHON_CAPI_SLOTS_H

#include "capi.h"

#define WORD(p) ((uint64_t)(uintptr_t)(p))

/* The function for each native by its number, or 0. */
extern const uint64_t capi_slot_functions[];
extern const size_t capi_slot_count;

/* The native that an API function stands for in a slot. Ends with zeros. */
struct capi_slot_name {
    uint64_t address;
    uint64_t native;
};
extern const struct capi_slot_name capi_slot_names[];

typedef int (*capi_visit)(PyObject *item, void *arg);

static inline uint64_t slot_call(uint32_t id, uint64_t a, uint64_t b,
    uint64_t c) {
    const uint64_t args[] = { a, b, c };
    return capi_call(id, args);
}

static inline PyObject *slot_object(uint32_t id, uint64_t a, uint64_t b,
    uint64_t c) {
    return (PyObject *)(uintptr_t)slot_call(id, a, b, c);
}

#define UNARY(id) static PyObject *s##id(PyObject *a) { \
    return slot_object(id, WORD(a), 0, 0); }
#define BINARY(id) static PyObject *s##id(PyObject *a, PyObject *b) { \
    return slot_object(id, WORD(a), WORD(b), 0); }
#define TERNARY(id) \
    static PyObject *s##id(PyObject *a, PyObject *b, PyObject *c) { \
    return slot_object(id, WORD(a), WORD(b), WORD(c)); }
#define RICHCMP(id) \
    static PyObject *s##id(PyObject *a, PyObject *b, int op) { \
    return slot_object(id, WORD(a), WORD(b), (uint64_t)op); }
#define HASH(id) static Py_ssize_t s##id(PyObject *a) { \
    return (Py_ssize_t)slot_call(id, WORD(a), 0, 0); }
#define LEN(id) HASH(id)
#define BOOL(id) static int s##id(PyObject *a) { \
    return (int)slot_call(id, WORD(a), 0, 0); }
#define CONTAINS(id) static int s##id(PyObject *a, PyObject *b) { \
    return (int)slot_call(id, WORD(a), WORD(b), 0); }
#define SETATTR(id) \
    static int s##id(PyObject *a, PyObject *b, PyObject *c) { \
    return (int)slot_call(id, WORD(a), WORD(b), WORD(c)); }
#define SSIZEARG(id) static PyObject *s##id(PyObject *a, Py_ssize_t i) { \
    return slot_object(id, WORD(a), (uint64_t)i, 0); }
#define SSIZEOBJARG(id) \
    static int s##id(PyObject *a, Py_ssize_t i, PyObject *c) { \
    return (int)slot_call(id, WORD(a), (uint64_t)i, WORD(c)); }
#define CALL(id) TERNARY(id)
#define INIT(id) SETATTR(id)
#define DEALLOC(id) static void s##id(PyObject *a) { \
    (void)slot_call(id, WORD(a), 0, 0); }
#define CLEAR(id) BOOL(id)
#define TRAVERSE(id) \
    static int s##id(PyObject *a, capi_visit visit, void *arg) { \
    return (int)slot_call(id, WORD(a), WORD(visit), WORD(arg)); }

#endif
