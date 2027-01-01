/* _ctypes over libffi: C memory, dynamic loading, foreign calls, callbacks.
 *
 * Addresses, handles and ffi_type pointers cross to Blood as uint64_t.
 *
 * A foreign call may call Python back, and Blood code must not have C frames
 * above it. So once a closure exists, each call runs on a second stack of the
 * same thread. A closure stores its arguments and switches back to the
 * interpreter's stack, where bp_ct_call returns "callback"; bp_ct_resume
 * switches to C again when the Python function is done. */

#define _GNU_SOURCE

#include "c_stack.h"

#include <dlfcn.h>
#include <errno.h>
#include <ffi.h>
#include <pthread.h>
#include <signal.h>
#include <stdatomic.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <wchar.h>

static void *ptr_of(uint64_t address) { return (void *)(uintptr_t)address; }
static uint64_t address_of(const void *p) { return (uint64_t)(uintptr_t)p; }

/* ---- memory ------------------------------------------------------------ */

/* Zeroed memory of at least one byte, or 0. */
uint64_t bp_ct_alloc(uint64_t size) {
    return address_of(calloc(size > 0 ? (size_t)size : 1, 1));
}

void bp_ct_free(uint64_t address) { free(ptr_of(address)); }

/* Loads an integer of 1, 2, 4 or 8 bytes, zero-extended. */
uint64_t bp_ct_load(uint64_t address, uint32_t size) {
    uint8_t v1; uint16_t v2; uint32_t v4; uint64_t v8;
    const void *p = ptr_of(address);
    switch (size) {
    case 1: memcpy(&v1, p, 1); return v1;
    case 2: memcpy(&v2, p, 2); return v2;
    case 4: memcpy(&v4, p, 4); return v4;
    default: memcpy(&v8, p, 8); return v8;
    }
}

void bp_ct_store(uint64_t address, uint32_t size, uint64_t value) {
    uint8_t v1 = (uint8_t)value;
    uint16_t v2 = (uint16_t)value;
    uint32_t v4 = (uint32_t)value;
    void *p = ptr_of(address);
    switch (size) {
    case 1: memcpy(p, &v1, 1); break;
    case 2: memcpy(p, &v2, 2); break;
    case 4: memcpy(p, &v4, 4); break;
    default: memcpy(p, &value, 8); break;
    }
}

double bp_ct_load_long_double(uint64_t address) {
    long double v;
    memcpy(&v, ptr_of(address), sizeof(v));
    return (double)v;
}

void bp_ct_store_long_double(uint64_t address, double value) {
    long double v = (long double)value;
    memset(ptr_of(address), 0, sizeof(v));
    memcpy(ptr_of(address), &v, sizeof(v));
}

uint64_t bp_ct_strlen(uint64_t address) {
    return (uint64_t)strlen((const char *)ptr_of(address));
}

uint64_t bp_ct_wcslen(uint64_t address) {
    return (uint64_t)wcslen((const wchar_t *)ptr_of(address));
}

void bp_ct_copy(uint64_t to, uint64_t from, uint64_t size) {
    if (size > 0) { memmove(ptr_of(to), ptr_of(from), (size_t)size); }
}

/* ---- dynamic loading ---------------------------------------------------- */

/* Names end in a NUL that their length includes. An empty name stands for
 * the running program. */
uint64_t bp_ct_dlopen(const uint8_t *name, size_t len, int32_t mode) {
    return address_of(dlopen(len > 0 ? (const char *)name : NULL, mode));
}

/* Whether the symbol exists; its address, which may be 0, goes to `out`. */
int32_t bp_ct_dlsym(uint64_t handle, const uint8_t *name, size_t len,
    uint64_t *out) {
    (void)len;
    (void)dlerror();
    *out = address_of(dlsym(ptr_of(handle), (const char *)name));
    return *out != 0;
}

int32_t bp_ct_dlclose(uint64_t handle) { return dlclose(ptr_of(handle)); }

/* Copies the text of this thread's last loader error. Returns its length,
 * or -1 if there is none. */
int32_t bp_ct_dlerror(uint8_t *out, size_t cap) {
    const char *text = dlerror();
    if (text == NULL) { return -1; }
    size_t len = strlen(text);
    if (len > cap) { len = cap; }
    memcpy(out, text, len);
    return (int32_t)len;
}

/* ---- types ------------------------------------------------------------- */

/* The ffi_type of a _ctypes type code, or 0. */
uint64_t bp_ct_basic_type(uint32_t code) {
    switch (code) {
    case 'b': case 'c': return address_of(&ffi_type_sint8);
    case 'B': case '?': return address_of(&ffi_type_uint8);
    case 'h': case 'v': return address_of(&ffi_type_sint16);
    case 'H': return address_of(&ffi_type_uint16);
    case 'i': case 'u': return address_of(&ffi_type_sint32);
    case 'I': return address_of(&ffi_type_uint32);
    case 'l': case 'q': return address_of(&ffi_type_sint64);
    case 'L': case 'Q': return address_of(&ffi_type_uint64);
    case 'f': return address_of(&ffi_type_float);
    case 'd': return address_of(&ffi_type_double);
    case 'g': return address_of(&ffi_type_longdouble);
    case 'z': case 'Z': case 'P': case 'O': case 's': case 'U':
        return address_of(&ffi_type_pointer);
    case ' ': return address_of(&ffi_type_void);
    default: return 0;
    }
}

/* Builds the type of a structure from those of its elements, in one block
 * that bp_ct_free releases. Returns 0 if memory is short. */
uint64_t bp_ct_struct_type(const uint64_t *elements, size_t n, uint64_t size,
    uint32_t alignment) {
    ffi_type *type = calloc(1, sizeof(*type) + (n + 1) * sizeof(ffi_type *));
    if (type == NULL) { return 0; }
    type->size = (size_t)size;
    type->alignment = (unsigned short)alignment;
    type->type = FFI_TYPE_STRUCT;
    type->elements = (ffi_type **)(type + 1);
    for (size_t i = 0; i < n; i++) {
        type->elements[i] = ptr_of(elements[i]);
    }
    return address_of(type);
}

/* ---- stack switching ---------------------------------------------------- */

/* bp_ct_switch(save, to) pushes the callee-saved registers, stores the stack
 * pointer in *save and continues on `to`. It leaves the signal mask and the
 * floating-point modes alone, since C may change them on purpose.
 * bp_ct_boot is where a new stack starts: it calls its function. */
void bp_ct_switch(void **save, void *to);
void bp_ct_boot(void);

#if defined(__x86_64__)
__asm__(
    ".text\n"
    ".globl bp_ct_switch\n.hidden bp_ct_switch\n"
    ".type bp_ct_switch,@function\n"
    "bp_ct_switch:\n"
    "  pushq %rbp\n  pushq %rbx\n  pushq %r12\n"
    "  pushq %r13\n  pushq %r14\n  pushq %r15\n"
    "  movq %rsp, (%rdi)\n"
    "  movq %rsi, %rsp\n"
    "  popq %r15\n  popq %r14\n  popq %r13\n"
    "  popq %r12\n  popq %rbx\n  popq %rbp\n"
    "  ret\n"
    ".size bp_ct_switch, .-bp_ct_switch\n"
    ".globl bp_ct_boot\n.hidden bp_ct_boot\n"
    ".type bp_ct_boot,@function\n"
    "bp_ct_boot:\n"
    "  movq %r12, %rdi\n"
    "  callq *%r13\n"
    "  ud2\n"
    ".size bp_ct_boot, .-bp_ct_boot\n");

static void *first_frame(char *top, void (*fn)(void *), void *arg) {
    /* The switch pops all seven words, and the ABI wants the stack to be
     * aligned at the call in bp_ct_boot. */
    uint64_t *sp = (uint64_t *)((uintptr_t)top & ~(uintptr_t)15) - 7;
    memset(sp, 0, 7 * sizeof(*sp));
    sp[2] = (uint64_t)(uintptr_t)fn;         /* r13 */
    sp[3] = address_of(arg);                 /* r12 */
    sp[6] = (uint64_t)(uintptr_t)bp_ct_boot; /* return address */
    return sp;
}
#elif defined(__aarch64__)
__asm__(
    ".text\n"
    ".globl bp_ct_switch\n.hidden bp_ct_switch\n"
    ".type bp_ct_switch,%function\n"
    "bp_ct_switch:\n"
    "  sub sp, sp, #160\n"
    "  stp x19, x20, [sp]\n  stp x21, x22, [sp, #16]\n"
    "  stp x23, x24, [sp, #32]\n  stp x25, x26, [sp, #48]\n"
    "  stp x27, x28, [sp, #64]\n  stp x29, x30, [sp, #80]\n"
    "  stp d8, d9, [sp, #96]\n  stp d10, d11, [sp, #112]\n"
    "  stp d12, d13, [sp, #128]\n  stp d14, d15, [sp, #144]\n"
    "  mov x9, sp\n"
    "  str x9, [x0]\n"
    "  mov sp, x1\n"
    "  ldp x19, x20, [sp]\n  ldp x21, x22, [sp, #16]\n"
    "  ldp x23, x24, [sp, #32]\n  ldp x25, x26, [sp, #48]\n"
    "  ldp x27, x28, [sp, #64]\n  ldp x29, x30, [sp, #80]\n"
    "  ldp d8, d9, [sp, #96]\n  ldp d10, d11, [sp, #112]\n"
    "  ldp d12, d13, [sp, #128]\n  ldp d14, d15, [sp, #144]\n"
    "  add sp, sp, #160\n"
    "  ret\n"
    ".size bp_ct_switch, .-bp_ct_switch\n"
    ".globl bp_ct_boot\n.hidden bp_ct_boot\n"
    ".type bp_ct_boot,%function\n"
    "bp_ct_boot:\n"
    "  mov x0, x19\n"
    "  blr x20\n"
    "  brk #1\n"
    ".size bp_ct_boot, .-bp_ct_boot\n");

static void *first_frame(char *top, void (*fn)(void *), void *arg) {
    uint64_t *sp = (uint64_t *)((uintptr_t)top & ~(uintptr_t)15) - 20;
    memset(sp, 0, 20 * sizeof(*sp));
    sp[0] = address_of(arg);                  /* x19 */
    sp[1] = (uint64_t)(uintptr_t)fn;          /* x20 */
    sp[11] = (uint64_t)(uintptr_t)bp_ct_boot; /* x30 */
    return sp;
}
#else
#error "ctypes_shim.c: no stack switch for this architecture"
#endif

#define STACK_SIZE ((size_t)8 << 20)
#define GUARD_SIZE ((size_t)64 << 10)
#define SPARE_STACKS 4

/* The most arguments of a call of words. */
#define MAX_WORDS 5u

/* CPython 3.12 exposes the interpreter pointer at byte 16. Preserve
 * the identity of the thread state across nested and successive calls. */
struct exception_item {
    void *value;
    struct exception_item *previous;
};

struct thread_handle {
    void *prev, *next, *interpreter;
    uint64_t reserved[9];
    void *raised;
    struct exception_item *handled;
    struct exception_item root;
    struct thread_handle *other;
};

_Static_assert(offsetof(struct thread_handle, raised) == 96, "raised");
_Static_assert(offsetof(struct thread_handle, handled) == 104, "handled");

/* Stacks of finished calls, kept for the next ones. */
struct stack_pool {
    int count;
    void *stacks[SPARE_STACKS];
    struct thread_handle *states;
};

static pthread_key_t g_pool_key;
static pthread_once_t g_pool_once = PTHREAD_ONCE_INIT;

static void free_pool(void *arg) {
    struct stack_pool *pool = arg;
    while (pool->count > 0) { munmap(pool->stacks[--pool->count], STACK_SIZE); }
    while (pool->states) {
        struct thread_handle *state = pool->states;
        pool->states = state->other;
        free(state);
    }
    free(pool);
}

static void create_pool_key(void) {
    (void)pthread_key_create(&g_pool_key, free_pool);
}

static struct stack_pool *thread_pool(void) {
    pthread_once(&g_pool_once, create_pool_key);
    struct stack_pool *pool = pthread_getspecific(g_pool_key);
    if (pool == NULL) {
        pool = calloc(1, sizeof(*pool));
        if (pool != NULL && pthread_setspecific(g_pool_key, pool) != 0) {
            free(pool);
            pool = NULL;
        }
    }
    return pool;
}

static void *take_stack(size_t *size) {
    *size = STACK_SIZE;
    struct stack_pool *pool = thread_pool();
    if (pool != NULL && pool->count > 0) { return pool->stacks[--pool->count]; }
    void *stack = mmap(NULL, STACK_SIZE, PROT_READ | PROT_WRITE,
        MAP_PRIVATE | MAP_ANONYMOUS | MAP_STACK | MAP_NORESERVE, -1, 0);
    /* RLIMIT_AS can tighten after startup. Keep the guard even when
     * only a smaller, single-use stack fits the remaining address space. */
    if (stack == MAP_FAILED && errno == ENOMEM) {
        *size = (size_t)512 << 10;
        stack = mmap(NULL, *size, PROT_READ | PROT_WRITE,
            MAP_PRIVATE | MAP_ANONYMOUS | MAP_STACK | MAP_NORESERVE, -1, 0);
    }
    if (stack == MAP_FAILED) { return NULL; }
    if (mprotect(stack, GUARD_SIZE, PROT_NONE) != 0) {
        munmap(stack, *size);
        return NULL;
    }
    return stack;
}

static void give_stack(void *stack, size_t size) {
    struct stack_pool *pool = thread_pool();
    if (size == STACK_SIZE && pool != NULL && pool->count < SPARE_STACKS) {
        pool->stacks[pool->count++] = stack;
    } else {
        munmap(stack, size);
    }
}

/* ---- calls -------------------------------------------------------------- */

/* The FUNCFLAG_* values of _ctypes. */
#define FLAG_PYTHONAPI 0x4u
#define FLAG_USE_ERRNO 0x8u

/* ctypes' own copy of errno, which get_errno and set_errno see. */
static _Thread_local int t_errno;

static void swap_errno(void) {
    int real = errno;
    errno = t_errno;
    t_errno = real;
}

int32_t bp_ct_get_errno(void) { return t_errno; }

int32_t bp_ct_set_errno(int32_t value) {
    int32_t old = t_errno;
    t_errno = value;
    return old;
}

/* What the interpreter needs to know to run a callback. */
struct callback { uint64_t user; void *result; void **args; int error; };

/* `args` holds the addresses of the arguments for libffi. In a call of words
 * it holds the arguments themselves. */
struct call {
    ffi_cif cif;
    void (*fn)(void);
    void *result;
    int of_words;
    unsigned count;
    uint64_t word;
    uint32_t flags;
    int done;
    int attached;
    int reports_state;
    void *thread_state;
    int transition;
    size_t stack_size;
    void *stack, *c_side, *python_side;
    struct call *outer;
    struct callback callback;
    ffi_type **types;
    void **args;
};

/* The innermost call of this thread that runs C code on a second stack. */
static _Thread_local struct call *t_call;

static struct thread_handle *state_handle(void *interpreter) {
    struct stack_pool *pool = thread_pool();
    if (!pool) abort();
    for (struct thread_handle *h = pool->states; h; h = h->other) {
        if (h->interpreter == interpreter) return h;
    }
    struct thread_handle *h = calloc(1, sizeof(*h));
    if (!h) abort();
    h->interpreter = interpreter;
    h->handled = &h->root;
    h->other = pool->states;
    pool->states = h;
    return h;
}

void *c_stack_state(void *interpreter) {
    struct call *c = t_call;
    if (!c->thread_state) {
        c->thread_state = state_handle(interpreter);
        /* Expose owned references only while the extension is running. */
        c->transition = 4;
        bp_ct_switch(&c->c_side, c->python_side);
    }
    return c->thread_state;
}

int c_stack_attached(void) {
    return t_call && t_call->attached;
}

static void change_attachment(struct call *c, int attached) {
    c->attached = attached;
    c->transition = attached ? 2 : 3;
    bp_ct_switch(&c->c_side, c->python_side);
}

void *c_stack_detach(void *state) {
    if (!c_stack_attached() || !state) abort();
    /* A nested Ensure may save and restore this same thread again. */
    t_call->thread_state = state;
    change_attachment(t_call, 0);
    return state;
}

void c_stack_restore(void *state) {
    if (!t_call || !state || t_call->thread_state != state ||
        t_call->attached) abort();
    change_attachment(t_call, 1);
}

/* A foreign pthread has no suspended interpreter stack here. Its
 * callbacks still use queue_callback independently for each callback. */
int c_stack_ensure_gil(void) {
    if (c_stack_attached()) return 0;
    if (t_call) change_attachment(t_call, 1);
    return 1;
}

void c_stack_release_gil(int previous) {
    if (previous == 1 && c_stack_attached()) change_attachment(t_call, 0);
}

/* Set for good by the first closure. Before that C cannot call back, so
 * calls run on the interpreter's stack. */
static atomic_int g_have_closures;

/* Calls a function whose arguments and result are integers or pointers. */
static uint64_t call_words(const struct call *c) {
    typedef uint64_t w;
    uint64_t a[MAX_WORDS] = { 0 };
    for (unsigned i = 0; i < c->count; i++) { a[i] = address_of(c->args[i]); }
    switch (c->count) {
    case 0: return ((w (*)(void))c->fn)();
    case 1: return ((w (*)(w))c->fn)(a[0]);
    case 2: return ((w (*)(w, w))c->fn)(a[0], a[1]);
    case 3: return ((w (*)(w, w, w))c->fn)(a[0], a[1], a[2]);
    case 4: return ((w (*)(w, w, w, w))c->fn)(a[0], a[1], a[2], a[3]);
    default:
        return ((w (*)(w, w, w, w, w))c->fn)(a[0], a[1], a[2], a[3], a[4]);
    }
}

static void run_call(struct call *c) {
    if (c->of_words) {
        c->word = call_words(c);
        return;
    }
    if (c->flags & FLAG_USE_ERRNO) { swap_errno(); }
    ffi_call(&c->cif, c->fn, c->result, c->args);
    if (c->flags & FLAG_USE_ERRNO) { swap_errno(); }
}

static void call_main(void *arg) {
    struct call *c = arg;
    run_call(c);
    c->done = 1;
    bp_ct_switch(&c->c_side, c->python_side);
}

/* Runs C until it returns or calls back. Returns 0 when the call is over,
 * and frees it, with the result of a call of words in out; or 1, with the
 * callback in out: call, user, result, args. A detached call can also
 * request attachment (2) or detachment (3) on its interpreter stack. */
static int32_t enter_c(struct call *c, uint64_t *out) {
    c->outer = t_call;
    t_call = c;
    bp_ct_switch(&c->python_side, c->c_side);
    t_call = c->outer;
    if (c->reports_state) out[4] = address_of(c->thread_state);
    if (c->done) {
        out[0] = c->word;
        give_stack(c->stack, c->stack_size);
        free(c);
        return 0;
    }
    out[0] = address_of(c);
    if (c->transition) {
        int transition = c->transition;
        c->transition = 0;
        return transition;
    }
    out[1] = c->callback.user;
    out[2] = address_of(c->callback.result);
    out[3] = address_of(c->callback.args);
    return 1;
}

int32_t bp_ct_resume(uint64_t call, uint64_t *out, size_t out_len) {
    struct call *c = ptr_of(call);
    return out_len < 4 || (c->reports_state && out_len < 5)
        ? -2 : enter_c(c, out);
}

static struct call *new_call(const uint64_t *types, size_t n,
    const uint64_t *values) {
    struct call *c = calloc(1, sizeof(*c) + n * (sizeof(void *) * 2));
    if (c == NULL) { return NULL; }
    c->types = (ffi_type **)(c + 1);
    c->args = (void **)(c->types + n);
    for (size_t i = 0; i < n; i++) {
        c->types[i] = ptr_of(types[i]);
        c->args[i] = ptr_of(values[i]);
    }
    return c;
}

/* Starts a call on a stack of its own. */
static int32_t start_call(struct call *c, uint64_t *out) {
    c->attached = c->of_words || (c->flags & FLAG_PYTHONAPI);
    c->stack = take_stack(&c->stack_size);
    if (c->stack == NULL) {
        free(c);
        return -2;
    }
    c->c_side = first_frame((char *)c->stack + c->stack_size,
        call_main, c);
    return enter_c(c, out);
}

/* Calls `fn`. `values` holds the address of each argument, and `result` that
 * of a buffer for at least 16 bytes. `fixed` is the number of declared
 * arguments: 0 if unknown, less than all of them for a variadic call.
 * Returns what enter_c returns, -1 if libffi refuses, -2 without memory. */
int32_t bp_ct_call(uint64_t fn, uint64_t result_type, uint64_t result,
    const uint64_t *types, size_t n, const uint64_t *values, size_t n_values,
    uint32_t fixed, uint32_t flags, uint64_t *out, size_t out_len) {
    if (n_values != n || out_len < 4) { return -2; }
    struct call *c = new_call(types, n, values);
    if (c == NULL) { return -2; }

    unsigned count = (unsigned)n;
    ffi_status status = fixed > 0 && fixed < count
        ? ffi_prep_cif_var(&c->cif, FFI_DEFAULT_ABI, fixed, count,
            ptr_of(result_type), c->types)
        : ffi_prep_cif(&c->cif, FFI_DEFAULT_ABI, count, ptr_of(result_type),
            c->types);
    if (status != FFI_OK) {
        free(c);
        return -1;
    }
    c->fn = (void (*)(void))(uintptr_t)fn;
    c->result = ptr_of(result);
    c->flags = flags;

    if (!atomic_load(&g_have_closures)) {
        run_call(c);
        free(c);
        return 0;
    }
    c->reports_state = out_len >= 5;
    return start_call(c, out);
}

/* Calls `fn` with integers or pointers. Returns what enter_c returns, or -2
 * without memory. */
int32_t bp_ct_call_words(uint64_t fn, const uint64_t *args, size_t n,
    uint64_t *out, size_t out_len) {
    if (n > MAX_WORDS || out_len < 4) { return -2; }
    struct call *c = new_call(args, n, args);
    if (c == NULL) { return -2; }
    c->fn = (void (*)(void))(uintptr_t)fn;
    c->of_words = 1;
    c->count = (unsigned)n;
    c->reports_state = out_len >= 5;
    return start_call(c, out);
}

/* ---- callbacks from threads that Python does not run --------------------- */

/* Such a thread has no interpreter to switch to. It queues its callback and
 * sleeps until an interpreter thread has served it. That one stands in for
 * it, so it takes over its signal mask and hands back a changed one. */
struct request {
    struct callback callback;
    sigset_t mask;
    int served;
    pthread_cond_t wake;
    struct request *next;
};

static pthread_mutex_t g_queue_lock = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t g_queue_filled = PTHREAD_COND_INITIALIZER;
static struct request *g_queue_head;
static struct request **g_queue_tail = &g_queue_head;

static void queue_callback(struct callback *callback) {
    struct request r = { .callback = *callback };
    pthread_cond_init(&r.wake, NULL);
    pthread_sigmask(SIG_SETMASK, NULL, &r.mask);
    pthread_mutex_lock(&g_queue_lock);
    *g_queue_tail = &r;
    g_queue_tail = &r.next;
    pthread_cond_signal(&g_queue_filled);
    while (!r.served) { pthread_cond_wait(&r.wake, &g_queue_lock); }
    t_errno = r.callback.error;
    pthread_mutex_unlock(&g_queue_lock);
    pthread_cond_destroy(&r.wake);
    pthread_sigmask(SIG_SETMASK, &r.mask, NULL);
}

/* Only the forking thread lives on in a child process. */
static void forget_queue(void) {
    pthread_mutex_init(&g_queue_lock, NULL);
    pthread_cond_init(&g_queue_filled, NULL);
    g_queue_head = NULL;
    g_queue_tail = &g_queue_head;
}

static void watch_forks(void) { pthread_atfork(NULL, NULL, forget_queue); }

/* Waits for a queued callback and fills out as enter_c does, with the
 * request in place of the call. Returns 0 if out is too short. */
int32_t bp_ct_next_request(uint64_t *out, size_t out_len) {
    if (out_len < 4) { return 0; }
    pthread_mutex_lock(&g_queue_lock);
    while (g_queue_head == NULL) {
        pthread_cond_wait(&g_queue_filled, &g_queue_lock);
    }
    struct request *r = g_queue_head;
    g_queue_head = r->next;
    if (g_queue_head == NULL) { g_queue_tail = &g_queue_head; }
    out[0] = address_of(r);
    out[1] = r->callback.user;
    out[2] = address_of(r->callback.result);
    out[3] = address_of(r->callback.args);
    pthread_mutex_unlock(&g_queue_lock);
    return 1;
}

/* The thread that serves a request calls this first. */
void bp_ct_begin_request(uint64_t request) {
    struct request *r = ptr_of(request);
    t_errno = r->callback.error;
    pthread_sigmask(SIG_SETMASK, &r->mask, NULL);
}

/* Wakes the sleeper; the request is gone then. */
void bp_ct_finish_request(uint64_t request) {
    struct request *r = ptr_of(request);
    pthread_mutex_lock(&g_queue_lock);
    r->served = 1;
    pthread_cond_signal(&r->wake);
    pthread_mutex_unlock(&g_queue_lock);
}

/* The end of a request that was begun. Its own state goes to the sleeper. */
void bp_ct_end_request(uint64_t request) {
    struct request *r = ptr_of(request);
    r->callback.error = t_errno;
    pthread_sigmask(SIG_SETMASK, NULL, &r->mask);
    bp_ct_finish_request(request);
}

static void serve_callback(struct callback *callback) {
    struct call *c = t_call;
    if (c != NULL) {
        c->callback = *callback;
        bp_ct_switch(&c->c_side, c->python_side);
    } else {
        queue_callback(callback);
    }
}

void c_stack_callback(uint64_t user, void *result, void **args) {
    struct callback callback = { user, result, args, 0 };
    serve_callback(&callback);
}

void c_stack_expect_callbacks(void) {
    static pthread_once_t once = PTHREAD_ONCE_INIT;
    pthread_once(&once, watch_forks);
    atomic_store(&g_have_closures, 1);
}

/* ---- closures ------------------------------------------------------------ */

struct closure {
    ffi_closure *writable;
    void *code;
    ffi_cif cif;
    uint64_t user;
    uint32_t flags;
    ffi_type *types[];
};

/* C gets zero if no Python code can run. libffi has room for an ffi_arg if
 * the result is a smaller number, but not if it is a structure. */
static void clear_result(const ffi_type *type, void *result) {
    size_t size = type->size;
    if (type->type == FFI_TYPE_VOID) { return; }
    if (type->type != FFI_TYPE_STRUCT && size < sizeof(ffi_arg)) {
        size = sizeof(ffi_arg);
    }
    memset(result, 0, size);
}

static void closure_main(ffi_cif *cif, void *result, void **args, void *user) {
    struct closure *closure = user;
    int error = errno;
    int copy = t_errno;
    int use_errno = (closure->flags & FLAG_USE_ERRNO) != 0;
    struct callback callback = {
        closure->user, result, args, use_errno ? error : 0
    };
    if (use_errno) { t_errno = error; }
    clear_result(cif->rtype, result);

    serve_callback(&callback);

    /* C sees the errno that Python set with ctypes.set_errno, if it asked
     * for that, and not one that the interpreter left behind. */
    errno = use_errno ? t_errno : error;
    t_errno = copy;
}

/* Makes a C function that passes `user` to the interpreter when called.
 * Returns the closure and its code address in `code`; or 0, with -1 in
 * `code` if libffi refuses and 0 without memory. */
uint64_t bp_ct_closure_new(uint64_t user, uint64_t result_type,
    const uint64_t *types, size_t n, uint32_t flags, uint64_t *code) {
    *code = 0;
    struct closure *closure =
        calloc(1, sizeof(*closure) + (n + 1) * sizeof(ffi_type *));
    if (closure == NULL) { return 0; }
    closure->writable = ffi_closure_alloc(sizeof(ffi_closure), &closure->code);
    if (closure->writable == NULL) {
        free(closure);
        return 0;
    }
    closure->user = user;
    closure->flags = flags;
    for (size_t i = 0; i < n; i++) { closure->types[i] = ptr_of(types[i]); }

    if (ffi_prep_cif(&closure->cif, FFI_DEFAULT_ABI, (unsigned)n,
            ptr_of(result_type), closure->types) != FFI_OK
        || ffi_prep_closure_loc(closure->writable, &closure->cif, closure_main,
            closure, closure->code) != FFI_OK) {
        ffi_closure_free(closure->writable);
        free(closure);
        *code = UINT64_MAX;
        return 0;
    }
    c_stack_expect_callbacks();
    *code = address_of(closure->code);
    return address_of(closure);
}

void bp_ct_closure_free(uint64_t address) {
    struct closure *closure = ptr_of(address);
    if (closure == NULL) { return; }
    ffi_closure_free(closure->writable);
    free(closure);
}

/* ---- functions that ctypes finds by address ------------------------------ */

/* Placeholders for _ctypes' own helpers. A call through a function pointer
 * recognizes their addresses, and the interpreter does the work. */
static void string_at_here(void) {}
static void wstring_at_here(void) { __asm__ volatile("nop"); }
static void cast_here(void) { __asm__ volatile("nop; nop"); }

uint64_t bp_ct_helper_address(uint32_t which) {
    switch (which) {
    case 0: return (uint64_t)(uintptr_t)memmove;
    case 1: return (uint64_t)(uintptr_t)memset;
    case 2: return (uint64_t)(uintptr_t)string_at_here;
    case 3: return (uint64_t)(uintptr_t)wstring_at_here;
    default: return (uint64_t)(uintptr_t)cast_here;
    }
}
