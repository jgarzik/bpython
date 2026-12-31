/* Types and their instances: the functions behind tp_alloc, tp_new and
 * tp_free, and a visitor that notes what a tp_traverse shows it. */
#include "capi.h"

#include <pthread.h>
#include <stdlib.h>
#include <string.h>

static uint64_t address_of(const void *p) { return (uint64_t)(uintptr_t)p; }

/* ---- memory of instances ------------------------------------------------- */

/* Extensions free other memory with this too, from PyObject_Malloc(). */
void capi_PyObject_Free(void *v) {
    if (capi_in_heap(v)) { capi__PyBp_Free(v); } else { free(v); }
}

void capi_PyObject_GC_Del(void *v) { capi_PyObject_Free(v); }

PyObject *capi_PyType_GenericNew(PyTypeObject *type, PyObject *args,
    PyObject *keywords) {
    (void)args;
    (void)keywords;
    return type->alloc(&type->head, 0);
}

uint64_t capi_PyType_GetFlags(PyTypeObject *type) { return type->flags; }

/* ---- the instance dict ---------------------------------------------------- */

/* For a tp_traverse. The collector knows the dict without C code. A second
 * visit would count its reference twice. */
int capi__PyObject_VisitManagedDict(PyObject *v,
    int (*visit)(PyObject *item, void *arg), void *arg) {
    (void)v;
    (void)visit;
    (void)arg;
    return 0;
}

/* ---- slots --------------------------------------------------------------- */

PyObject *capi_PyObject_SelfIter(PyObject *v) {
    capi_Py_IncRef(v);
    return v;
}

/* ---- for the interpreter ------------------------------------------------- */

void bp_capi_clear(uint64_t start, uint64_t size) {
    memset((void *)(uintptr_t)start, 0, (size_t)size);
}

/* Fills in what all types have in common. The struct is empty, apart from
 * its head. */
void bp_capi_type_start(uint64_t address) {
    struct heap_type *t = (struct heap_type *)(uintptr_t)address;
    t->type.as_async = t->async;
    t->type.as_number = t->number;
    t->type.as_mapping = t->mapping;
    t->type.as_sequence = t->sequence;
    t->type.as_buffer = t->buffer;
    t->type.alloc = capi_PyType_GenericAlloc;
    t->type.free = capi_PyObject_Free;
}

/* Functions of the API that extensions use as slots and that the interpreter
 * has too. src/capi/types.blood knows them by these numbers. */
uint64_t bp_capi_slot_function(uint32_t which) {
    switch (which) {
    case 0: return address_of((void *)(uintptr_t)capi_PyObject_GenericGetAttr);
    case 1: return address_of((void *)(uintptr_t)capi_PyObject_GenericSetAttr);
    case 2:
        return address_of((void *)(uintptr_t)capi_PyObject_HashNotImplemented);
    default: return 0;
    }
}

/* ---- tp_traverse --------------------------------------------------------- */

/* The objects that a tp_traverse visited. The interpreter reads the fields
 * by their offsets. The collectors of several interpreters take turns. */
static struct visitor {
    int (*visit)(PyObject *v, void *arg);
    uint64_t count;
    PyObject **items;
    uint64_t room;
} g_visitor;

static pthread_mutex_t g_visitor_lock = PTHREAD_MUTEX_INITIALIZER;

/* Without memory an object is left out. The collector then takes it for one
 * that something else refers to, and keeps it. */
static int visit(PyObject *v, void *arg) {
    struct visitor *all = arg;
    if (all->count == all->room) {
        uint64_t room = all->room == 0 ? 64 : all->room * 2;
        PyObject **more =
            realloc(all->items, (size_t)room * sizeof(*more));
        if (more == NULL) { return 0; }
        all->items = more;
        all->room = room;
    }
    all->items[all->count++] = v;
    return 0;
}

/* Lends the visitor to a thread until bp_capi_visited(). */
uint64_t bp_capi_visitor(void) {
    pthread_mutex_lock(&g_visitor_lock);
    g_visitor.visit = visit;
    g_visitor.count = 0;
    return address_of(&g_visitor);
}

void bp_capi_visited(void) { pthread_mutex_unlock(&g_visitor_lock); }
