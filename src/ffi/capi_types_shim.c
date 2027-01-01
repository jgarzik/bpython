#define _GNU_SOURCE
/* Types and their instances: the functions behind tp_alloc, tp_new and
 * tp_free, and a visitor that notes what a tp_traverse shows it. */
#include "capi.h"
#include "capi_slots.h"

#include <errno.h>
#include <ffi.h>
#include <limits.h>
#include <locale.h>
#include <math.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static uint64_t address_of(const void *p) { return (uint64_t)(uintptr_t)p; }

/* ---- memory of instances ------------------------------------------------- */
/* CPython returns distinct freeable blocks even for zero-sized requests. */
static void *allocate(size_t count, size_t width, int zero) {
    if (!count || !width) count = width = 1;
    if (count > PTRDIFF_MAX / width) return NULL;
    return zero ? calloc(count, width) : malloc(count * width);
}

void *capi_PyMem_RawMalloc(size_t n) { return allocate(1, n, 0); }
void *capi_PyMem_Malloc(size_t n) { return allocate(1, n, 0); }
void *capi_PyObject_Malloc(size_t n) { return allocate(1, n, 0); }

void *capi_PyMem_RawCalloc(size_t n, size_t width) {
    return allocate(n, width, 1);
}

void *capi_PyMem_Calloc(size_t n, size_t width) {
    return allocate(n, width, 1);
}

void *capi_PyObject_Calloc(size_t n, size_t width) {
    return allocate(n, width, 1);
}

void *capi_PyMem_RawRealloc(void *p, size_t n) {
    if (n > PTRDIFF_MAX) return NULL;
    return realloc(p, n ? n : 1);
}

void *capi_PyMem_Realloc(void *p, size_t n) {
    return capi_PyMem_RawRealloc(p, n);
}

/* Inspect the twin directly. C may still be filling the allocation made
 * by PyBytes_FromStringAndSize(NULL, n) when it asks for the buffer. */
struct bytes_object {
    PyObject head;
    Py_ssize_t size, hash;
    char data[];
};

_Static_assert(offsetof(struct bytes_object, data) == 32, "bytes data");

static struct bytes_object *as_bytes(PyObject *v) {
    if (v && capi_is(v, CAPI_FLAG_BYTES)) return (struct bytes_object *)v;
    char msg[256];
    snprintf(msg, sizeof(msg), "expected bytes, %.200s found",
             v ? v->type->name : "NULL");
    capi__PyBp_TypeError(msg);
    return NULL;
}

Py_ssize_t capi_PyBytes_Size(PyObject *v) {
    struct bytes_object *b = as_bytes(v);
    return b ? b->size : -1;
}

char *capi_PyBytes_AsString(PyObject *v) {
    struct bytes_object *b = as_bytes(v);
    return b ? b->data : NULL;
}

int capi_PyBytes_AsStringAndSize(PyObject *v, char **out, Py_ssize_t *size) {
    struct bytes_object *b = as_bytes(v);
    if (!b) return -1;
    *out = b->data;
    if (size) {
        *size = b->size;
    } else if (memchr(b->data, 0, (size_t)b->size)) {
        capi__PyBp_ValueError("embedded null byte");
        return -1;
    }
    return 0;
}

void capi_PyMem_RawFree(void *p) { free(p); }
void capi_PyMem_Free(void *p) { free(p); }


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

/* The `tp_iternext` of a Python class without `__next__`. */
PyObject *capi__PyObject_NextNotImplemented(PyObject *v) {
    char text[256];
    (void)snprintf(text, sizeof(text), "'%.200s' object is not iterable",
        v->type->name);
    capi__PyBp_TypeError(text);
    return NULL;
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

static int is_empty(void *const *table, size_t n) {
    for (size_t i = 0; i < n; i++) {
        if (table[i] != NULL) { return 0; }
    }
    return 1;
}

#define COUNT(table) (sizeof(table) / sizeof(*(table)))

/* Takes the tables without a function from a static type, which has none in
 * CPython either. */
void bp_capi_type_trim(uint64_t address) {
    struct heap_type *t = (struct heap_type *)(uintptr_t)address;
    if (is_empty(t->async, COUNT(t->async))) { t->type.as_async = NULL; }
    if (is_empty(t->number, COUNT(t->number))) { t->type.as_number = NULL; }
    if (is_empty(t->mapping, COUNT(t->mapping))) { t->type.as_mapping = NULL; }
    if (is_empty(t->sequence, COUNT(t->sequence))) {
        t->type.as_sequence = NULL;
    }
    if (is_empty(t->buffer, COUNT(t->buffer))) { t->type.as_buffer = NULL; }
}

/* The address of the field of a type that has this offset in a type on the
 * heap, or 0 if it is in a table that the type does not have. */
uint64_t bp_capi_type_field(uint64_t address, uint64_t offset) {
    struct type *t = (struct type *)(uintptr_t)address;
    const struct { size_t start; void **table; } tables[] = {
        { offsetof(struct heap_type, buffer), t->as_buffer },
        { offsetof(struct heap_type, sequence), t->as_sequence },
        { offsetof(struct heap_type, mapping), t->as_mapping },
        { offsetof(struct heap_type, number), t->as_number },
        { offsetof(struct heap_type, async), t->as_async },
    };
    for (size_t i = 0; i < COUNT(tables); i++) {
        if (offset < tables[i].start) { continue; }
        if (tables[i].table == NULL) { return 0; }
        return address_of(tables[i].table) + offset - tables[i].start;
    }
    return address + offset;
}

/* Gives a static type of an extension what it has from its base as a whole:
 * the tables that it does not have itself, and how its memory is managed. */
void bp_capi_type_inherit(uint64_t address, uint64_t base_address) {
    struct type *t = (struct type *)(uintptr_t)address;
    const struct type *base = (struct type *)(uintptr_t)base_address;
    if (t->as_async == NULL) { t->as_async = base->as_async; }
    if (t->as_number == NULL) { t->as_number = base->as_number; }
    if (t->as_mapping == NULL) { t->as_mapping = base->as_mapping; }
    if (t->as_sequence == NULL) { t->as_sequence = base->as_sequence; }
    if (t->as_buffer == NULL) { t->as_buffer = base->as_buffer; }
    if (t->alloc == NULL) { t->alloc = base->alloc; }
    if (t->free == NULL) { t->free = base->free; }
    if (t->is_gc == NULL) { t->is_gc = base->is_gc; }
}

/* A static type as its extension defines it. To make it ready changes the
 * struct, which all interpreters share and may do at the same time. */
struct original {
    struct original *next;
    struct type *type;
    uint64_t number;    /* counts the static types of this process from 1 on */
    struct heap_type copy;
};

static void copy_table(void **to, size_t size, void **table, void ***field) {
    if (table == NULL) { return; }
    memcpy(to, table, size);
    *field = to;
}

static void copy_type(struct heap_type *to, const struct type *t) {
    to->type = *t;
    copy_table(to->async, sizeof(to->async), t->as_async, &to->type.as_async);
    copy_table(to->number, sizeof(to->number), t->as_number,
        &to->type.as_number);
    copy_table(to->mapping, sizeof(to->mapping), t->as_mapping,
        &to->type.as_mapping);
    copy_table(to->sequence, sizeof(to->sequence), t->as_sequence,
        &to->type.as_sequence);
    copy_table(to->buffer, sizeof(to->buffer), t->as_buffer,
        &to->type.as_buffer);
}

static pthread_mutex_t originals_lock = PTHREAD_MUTEX_INITIALIZER;
static struct original *originals;

/* The place that links to the original of a type, or the end of the list. */
static struct original **find_original(uint64_t address) {
    struct original **o = &originals;
    while (*o != NULL && address_of((*o)->type) != address) {
        o = &(*o)->next;
    }
    return o;
}

static struct original *new_original(struct type *t) {
    static uint64_t last;
    struct original *o = calloc(1, sizeof(*o));
    if (o == NULL) { return NULL; }
    o->type = t;
    o->number = ++last;
    copy_type(&o->copy, t);
    return o;
}

/* The address of the copy of a static type, which the first call for the type
 * makes, or 0 without memory. */
uint64_t bp_capi_type_original(uint64_t address) {
    pthread_mutex_lock(&originals_lock);
    struct original **o = find_original(address);
    if (*o == NULL) { *o = new_original((struct type *)(uintptr_t)address); }
    uint64_t copy = *o == NULL ? 0 : address_of(&(*o)->copy);
    pthread_mutex_unlock(&originals_lock);
    return copy;
}

/* The number of the static type with this copy. */
uint64_t bp_capi_type_number(uint64_t original) {
    const char *copy = (const char *)(uintptr_t)original;
    const void *o = copy - offsetof(struct original, copy);
    return ((const struct original *)o)->number;
}

/* Lets C code repair a type that could not be made ready. The copy stays in
 * memory, as another thread may read it. */
void bp_capi_type_forget(uint64_t address) {
    pthread_mutex_lock(&originals_lock);
    struct original **o = find_original(address);
    if (*o != NULL && ((*o)->type->flags & CAPI_TYPE_READY) == 0) {
        *o = (*o)->next;
    }
    pthread_mutex_unlock(&originals_lock);
}

/* The C function for the native with this number in a slot, or 0. */
uint64_t bp_capi_slot_function(uint64_t native) {
    return native < capi_slot_count ? capi_slot_functions[native] : 0;
}

/* The native behind a C function that came from bp_capi_slot_function(), or 0
 * for one of an extension. */
uint64_t bp_capi_slot_native(uint64_t function) {
    for (const struct capi_slot_name *s = capi_slot_names; s->address; s++) {
        if (s->address == function) { return s->native; }
    }
    for (uint64_t i = 0; i < capi_slot_count; i++) {
        if (capi_slot_functions[i] == function) { return i; }
    }
    return 0;
}

/* What stands for a missing `__next__`. */
uint64_t bp_capi_slot_no_next(void) {
    return WORD(capi__PyObject_NextNotImplemented);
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

/* Whether a tp_traverse of C passes on the visitor of the collector. */
int32_t bp_capi_is_visitor(uint64_t function) {
    return function == address_of((void *)(uintptr_t)visit);
}

/* Notes an object like a visit from C. */
void bp_capi_visit(uint64_t visitor, uint64_t item) {
    (void)visit((PyObject *)(uintptr_t)item, (void *)(uintptr_t)visitor);
}

void bp_capi_visited(void) { pthread_mutex_unlock(&g_visitor_lock); }

PyObject *capi_PyTuple_Pack(Py_ssize_t n, ...) {
    PyObject *result = capi_PyTuple_New(n);
    if (!result) return NULL;
    struct tuple *tuple = (struct tuple *)result;
    va_list args;
    va_start(args, n);
    for (Py_ssize_t i = 0; i < n; i++) {
        PyObject *item = va_arg(args, PyObject *);
        capi_Py_IncRef(item);
        tuple->items[i] = item;
    }
    va_end(args);
    return result;
}

PyObject *capi_PyObject_Init(PyObject *obj, PyTypeObject *type) {
    if (!obj) return capi_PyErr_NoMemory();
    obj->type = type;
    obj->refs = 1;
    if (type->flags & (1u << 9)) capi_Py_IncRef(&type->head);
    return obj;
}

/* Capture errno before switching stacks. */
PyObject *capi_PyErr_SetFromErrno(PyObject *type) {
    return capi__PyBp_FromErrno(type, errno);
}

/* Python accepts 0b and 0o, but no implicit octal or sign on unsigned
 * input. The callers use the stop position even when a prefix is empty. */
static const char *skip_space(const char *s) {
    return s + strspn(s, " \t\r\n\v\f");
}

uint64_t capi_PyOS_strtoul(const char *s, char **end, int base) {
    s = skip_space(s);
    if (*s == '0') {
        int marker = s[1] | 32;
        int radix = marker == 'b' ? 2 : marker == 'o' ? 8 :
                    marker == 'x' ? 16 : 0;
        if (radix && (!base || base == radix)) {
            base = radix;
            s += 2;
            int c = (unsigned char)*s;
            if (!(c >= '0' && c < '0' + (base < 10 ? base : 10)) &&
                !(base == 16 && (c | 32) >= 'a' && (c | 32) <= 'f')) {
                if (end) *end = (char *)s - 1;
                return 0;
            }
        } else if (!base) {
            if (end) *end = (char *)skip_space(s + strspn(s, "0"));
            return 0;
        }
    }
    if (*s == '+' || *s == '-' || base == 1 || base < 0 || base > 36) {
        if (end) *end = (char *)s;
        return 0;
    }
    return strtoul(s, end, base ? base : 10);
}

int64_t capi_PyOS_strtol(const char *s, char **end, int base) {
    s = skip_space(s);
    int negative = *s == '-';
    if (negative || *s == '+') s++;
    uint64_t n = capi_PyOS_strtoul(s, end, base);
    if (n <= INT64_MAX) return negative ? -(int64_t)n : (int64_t)n;
    if (negative && n == (UINT64_C(1) << 63)) return INT64_MIN;
    errno = ERANGE;
    return INT64_MAX;
}

/* Keep the caller's locale intact, including on concurrent imports. */
double capi_PyOS_string_to_double(const char *s, char **end, PyObject *exc) {
    locale_t loc = newlocale(LC_NUMERIC_MASK, "C", (locale_t)0);
    if (!loc) {
        if (end) *end = (char *)s;
        capi_PyErr_NoMemory();
        return -1;
    }
    const char *digits = s + (*s == '+' || *s == '-');
    double value = 0;
    char *stop = (char *)s;
    errno = 0;
    if (digits[0] == '0' && (digits[1] | 32) == 'x') {
        stop = (char *)digits + 1;
        if (*s == '-') value = -0.0;
    } else if (skip_space(s) == s) {
        value = strtod_l(s, &stop, loc);
        if (isnan(value)) stop = (char *)digits + 3;
    }
    int overflow = errno == ERANGE && isinf(value);
    freelocale(loc);
    if (end) *end = stop;
    char message[256];
    if (stop == s || (!end && *stop)) {
        snprintf(message, sizeof(message),
                 "could not convert string to float: '%.200s'", s);
        capi__PyBp_ValueError(message);
        return -1;
    }
    if (overflow && exc) {
        snprintf(message, sizeof(message),
                 "value too large to convert to float: '%.200s'", s);
        capi_PyErr_SetString(exc, message);
        return -1;
    }
    return value;
}

void capi__Py_FatalErrorFunc(const char *func, const char *message) {
    fprintf(stderr, "Fatal Python error: %s: %s\n",
            func ? func : "<unknown>", message ? message : "<no message>");
    abort();
}
/* A Blood builtin has no PyMethodDef of its own. Direct callers pass
 * only the receiver, so bind the callable in a libffi closure. */
struct builtin_def {
    char *name;
    void *entry;
    int flags;
    char *doc;
    char *owned_doc;
    ffi_closure *closure;
    ffi_cif cif;
};

static void invoke_builtin(ffi_cif *cif, void *result, void **args, void *fn) {
    (void)cif;
    *(PyObject **)result = capi_PyObject_Call(fn, *(PyObject **)args[1],
                                              *(PyObject **)args[2]);
}

void bp_capi_builtin(uint64_t address, uint64_t name, uint64_t doc) {
    static ffi_type *args[] = {
        &ffi_type_pointer, &ffi_type_pointer, &ffi_type_pointer
    };
    struct builtin_def *def = calloc(1, sizeof(*def));
    if (!def) abort();
    def->name = (char *)(uintptr_t)name;
    def->owned_doc = def->doc = (char *)(uintptr_t)doc;
    def->flags = 3; /* METH_VARARGS | METH_KEYWORDS */
    def->closure = ffi_closure_alloc(sizeof(ffi_closure), &def->entry);
    void *fn = (void *)(uintptr_t)address;
    if (!def->closure ||
        ffi_prep_cif(&def->cif, FFI_DEFAULT_ABI, 3, &ffi_type_pointer,
                     args) != FFI_OK ||
        ffi_prep_closure_loc(def->closure, &def->cif, invoke_builtin,
                             fn, def->entry) != FFI_OK) {
        abort();
    }
    memcpy((char *)fn + 16, &def, sizeof(def));
    PyObject *(*vector)(PyObject *, const void *, uint64_t, PyObject *) =
        capi_PyObject_Vectorcall;
    memcpy((char *)fn + 48, &vector, sizeof(vector));
}

void bp_capi_free_builtin(uint64_t address) {
    struct builtin_def *def = (struct builtin_def *)(uintptr_t)address;
    ffi_closure_free(def->closure);
    free(def->name);
    free(def->owned_doc);
    free(def);
}

uint64_t bp_capi_vector_adapter(void) {
    return (uint64_t)(uintptr_t)capi_PyVectorcall_Call;
}
