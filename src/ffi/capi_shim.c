/* The C side of the C API: the memory where extension modules see objects,
 * the way from an API function into the interpreter, and the numbers that are
 * no objects in the interpreter. src/capi has the other side. */
#define _GNU_SOURCE

#include "capi.h"

#include "c_stack.h"
#include "capi_symbols.h"

#include <limits.h>
#include <pthread.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

static void *ptr_of(uint64_t address) { return (void *)(uintptr_t)address; }
static uint64_t address_of(const void *p) { return (uint64_t)(uintptr_t)p; }

/* ---- memory of the twins ------------------------------------------------- */

/* From g_ranges_start on, each interpreter has a range of this many bytes for
 * its twins. Other memory may lie between them, so this has the size of what
 * is mapped in each. */
#define RANGE_SHIFT 32
#define MAX_RANGES 8192

static uint64_t g_ranges_start;
static _Atomic uint64_t g_mapped[MAX_RANGES];

void bp_capi_set_ranges(uint64_t start) { g_ranges_start = start; }

static void set_mapped(uint64_t start, uint64_t size) {
    atomic_store(&g_mapped[(start - g_ranges_start) >> RANGE_SHIFT], size);
}

/* Maps memory for the twins of a heap. The system fills in the pages that
 * are used. Returns whether the range was free. */
int32_t bp_capi_map(uint64_t start, uint64_t size) {
    void *got = mmap(ptr_of(start), (size_t)size, PROT_READ | PROT_WRITE,
        MAP_PRIVATE | MAP_ANONYMOUS | MAP_NORESERVE | MAP_FIXED_NOREPLACE,
        -1, 0);
    if (got == MAP_FAILED) { return 0; }
    if (got != ptr_of(start)) {
        /* A kernel older than the flag takes the address as a hint. */
        (void)munmap(got, (size_t)size);
        return 0;
    }
    set_mapped(start, size);
    return 1;
}

/* Gives back the memory at `start`, except for the first `keep` bytes. */
void bp_capi_unmap(uint64_t start, uint64_t size, uint64_t keep) {
    uint64_t page = (uint64_t)sysconf(_SC_PAGESIZE);
    keep = (keep + page - 1) / page * page;
    if (keep >= size) { return; }
    set_mapped(start, keep);
    (void)munmap(ptr_of(start + keep), (size_t)(size - keep));
}

int capi_in_heap(const void *p) {
    /* An address below the start becomes a very large offset. */
    uint64_t offset = address_of(p) - g_ranges_start;
    uint64_t range = offset >> RANGE_SHIFT;
    if (range >= MAX_RANGES) { return 0; }
    return offset - (range << RANGE_SHIFT) < atomic_load_explicit(
        &g_mapped[range], memory_order_relaxed);
}

int32_t bp_capi_in_heap(uint64_t address) {
    return capi_in_heap(ptr_of(address));
}

/* ---- into the interpreter ------------------------------------------------ */

int capi_PyGILState_Ensure(void) {
    return c_stack_ensure_gil();
}

void capi_PyGILState_Release(int previous) {
    c_stack_release_gil(previous);
}

/* Marks the number of an API function, as against a ctypes callback. */
#define API_CALL (UINT64_C(1) << 63)

uint64_t capi_call(uint32_t id, const uint64_t *args) {
    uint64_t result = 0;
    void **words = (void **)(uintptr_t)args;
    c_stack_callback(API_CALL | id, &result, words);
    return result;
}

/* ---- symbols ------------------------------------------------------------- */

PyObject *capi_none;

static struct capi_symbol *g_symbols;
static size_t g_count, g_room;

static int add_symbol(const char *name, uint64_t address, int is_data) {
    if (g_count == g_room) {
        size_t room = g_room == 0 ? 1024 : g_room * 2;
        struct capi_symbol *more = realloc(g_symbols, room * sizeof(*more));
        if (more == NULL) { return 0; }
        g_symbols = more;
        g_room = room;
    }
    g_symbols[g_count++] = (struct capi_symbol){ name, address, is_data };
    return 1;
}

/* Adds a data symbol: the object at `address`, or a variable that has this
 * value, be it a pointer or an int. The name ends in a NUL that its length
 * includes. */
int32_t bp_capi_add_data(const uint8_t *name, size_t len, uint64_t address,
    uint32_t variable) {
    char *copy = malloc(len);
    uint64_t *cell = variable ? malloc(sizeof(*cell)) : NULL;
    if (copy == NULL || (variable && cell == NULL)) {
        free(copy);
        free(cell);
        return 0;
    }
    memcpy(copy, name, len);
    if (strcmp(copy, "_Py_NoneStruct") == 0) { capi_none = ptr_of(address); }
    if (cell != NULL) {
        *cell = address;
        address = address_of(cell);
    }
    if (!add_symbol(copy, address, 1)) {
        free(copy);
        free(cell);
        return 0;
    }
    return 1;
}

/* The registry is built once under the process C API lock. Extensions
 * retain pointers to these entries, so copy both borrowed Blood slices
 * and keep the storage for the lifetime of the published symbols. */
struct frozen_entry {
    const char *name;
    const unsigned char *code;
    int size;
    int is_package;
    PyObject *(*get_code)(void);
};

static struct frozen_group {
    const char *symbol;
    struct frozen_entry *entries;
    size_t count;
} frozen_groups[] = {
    { "_PyImport_FrozenBootstrap", NULL, 0 },
    { "_PyImport_FrozenStdlib", NULL, 0 },
    { "_PyImport_FrozenTest", NULL, 0 },
};

int32_t bp_capi_add_frozen(uint32_t group, const uint8_t *name, size_t len,
    const uint8_t *code, size_t size, int32_t is_package) {
    if (group >= sizeof(frozen_groups) / sizeof(*frozen_groups) ||
        len == 0 || name[len - 1] != 0 || size == 0 || size > INT_MAX ||
        len > SIZE_MAX - size) { return 0; }
    struct frozen_group *g = &frozen_groups[group];
    uint8_t *data = malloc(len + size);
    if (data == NULL) { return 0; }
    struct frozen_entry *entries = reallocarray(g->entries, g->count + 2,
        sizeof(*entries));
    if (entries == NULL) {
        free(data);
        return 0;
    }
    memcpy(data, name, len);
    memcpy(data + len, code, size);
    g->entries = entries;
    entries[g->count++] = (struct frozen_entry){
        (char *)data, data + len, (int)size, is_package, NULL
    };
    entries[g->count] = (struct frozen_entry){0};
    return 1;
}

static void make_small_numbers(uint64_t type);

/* Py_UNICODE_ISSPACE uses this table directly for ASCII. */
static const unsigned char ascii_space[128] = {
    [9] = 1, [10] = 1, [11] = 1, [12] = 1, [13] = 1,
    [28] = 1, [29] = 1, [30] = 1, [31] = 1, [32] = 1,
};

/* Offers all functions and the data symbols added before to the extensions
 * that are loaded from now on. */
int32_t bp_capi_publish(uint64_t int_type) {
    make_small_numbers(int_type);
    if (!add_symbol("_Py_ascii_whitespace", address_of(ascii_space), 1)) {
        return 0;
    }
    size_t count = sizeof(frozen_groups) / sizeof(*frozen_groups);
    for (size_t i = 0; i < count; ++i) {
        struct frozen_group *g = &frozen_groups[i];
        if (!add_symbol(g->symbol, address_of(&g->entries), 1)) { return 0; }
    }
    for (const struct capi_symbol *s = capi_function_symbols; s->name; s++) {
        if (!add_symbol(s->name, s->address, 0)) { return 0; }
    }
    if (capi_symbols_load(g_symbols, g_count) == NULL) { return 0; }
    c_stack_expect_callbacks();
    return 1;
}

/* ---- numbers that are no objects ----------------------------------------- */

#define SMALL_MIN (-5)
#define SMALL_MAX 256

static struct number g_small[SMALL_MAX - SMALL_MIN + 1];

static void fill_number(struct number *n, uint64_t type, uint64_t refs,
    int64_t value) {
    uint64_t size = value < 0 ? 0 - (uint64_t)value : (uint64_t)value;
    uint64_t digits = size >> 30 != 0 ? 2 : size != 0;
    uint64_t sign = value < 0 ? 2 : value == 0;
    n->head.refs = refs;
    n->head.type = ptr_of(type);
    n->tag = digits << 3 | sign;
    n->digits[0] = (uint32_t)(size & 0x3fffffff);
    n->digits[1] = (uint32_t)(size >> 30);
}

/* Made at once, since interpreters share them. */
static void make_small_numbers(uint64_t type) {
    for (int64_t i = SMALL_MIN; i <= SMALL_MAX; i++) {
        fill_number(&g_small[i - SMALL_MIN], type, CAPI_IMMORTAL, i);
    }
}

/* The C struct of an int of up to 60 bits, with one reference for the
 * caller, or 0 without memory. Small ones live for ever. */
uint64_t bp_capi_number(uint64_t type, int64_t value) {
    if (value >= SMALL_MIN && value <= SMALL_MAX) {
        return address_of(&g_small[value - SMALL_MIN]);
    }
    struct number *n = malloc(sizeof(*n));
    if (n != NULL) { fill_number(n, type, 1, value); }
    return address_of(n);
}

int64_t bp_capi_number_value(uint64_t address) {
    const struct number *n = ptr_of(address);
    int64_t size = (int64_t)n->digits[0];
    if (n->tag >> 3 > 1) { size |= (int64_t)n->digits[1] << 30; }
    if (n->tag >> 3 == 0) { size = 0; }
    return (n->tag & 3) == 2 ? -size : size;
}

/* The same for a float. */
uint64_t bp_capi_real(uint64_t type, double value) {
    struct real *r = malloc(sizeof(*r));
    if (r != NULL) {
        *r = (struct real){ { 1, ptr_of(type) }, value };
    }
    return address_of(r);
}

/* ---- module definitions -------------------------------------------------- */

struct module_def {
    PyObject head;
    void *init;
    int64_t number;
};

/* Marks a definition as an object of `type` and gives it a number, unless it
 * has one. Interpreters may load the same module at the same time. */
void bp_capi_def_start(uint64_t address, uint64_t type) {
    static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
    static int64_t last;
    struct module_def *def = ptr_of(address);
    pthread_mutex_lock(&lock);
    if (def->number == 0) {
        def->head.refs = 1;
        def->head.type = ptr_of(type);
        def->number = ++last;
    }
    pthread_mutex_unlock(&lock);
}

/* ---- the end of an object ------------------------------------------------ */

/* C dropped its last reference. Outside of the heap there are the numbers
 * from above, and static objects of extensions, which stay. */
void capi__Py_Dealloc(PyObject *v) {
    if (capi_in_heap(v)) {
        capi__PyBp_Dealloc(v);
    } else if (capi_in_heap(v->type)) {
        free(v);
    }
}

/* ---- Py_XINCREF and Py_XDECREF as functions ------------------------------ */

void capi_Py_IncRef(PyObject *v) {
    if (v != NULL && v->refs != CAPI_IMMORTAL) { v->refs++; }
}

void capi_Py_DecRef(PyObject *v) {
    if (v == NULL || v->refs == CAPI_IMMORTAL) { return; }
    if (--v->refs == 0) { capi__Py_Dealloc(v); }
}

/* ---- text ---------------------------------------------------------------- */

int capi_PyOS_vsnprintf(char *out, size_t size, const char *format,
    va_list args) {
    int n = vsnprintf(out, size, format, args);
    if (size > 0) { out[size - 1] = '\0'; }
    return n;
}

int capi_PyOS_snprintf(char *out, size_t size, const char *format, ...) {
    va_list args;
    va_start(args, format);
    int n = capi_PyOS_vsnprintf(out, size, format, args);
    va_end(args);
    return n;
}

Py_complex capi_PyComplex_AsCComplex(PyObject *value) {
    Py_complex result = {-1.0, 0.0};
    capi__PyBp_ComplexParts(value, &result);
    return result;
}
