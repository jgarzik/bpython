/* Each code object gets a distinct native return PC for Linux perf.
 * Executable slots live for the process lifetime. Reusing a PC would
 * relabel old samples, even after the code object has been collected. */
#define _GNU_SOURCE
#include <stdint.h>
#include <stddef.h>
#include <string.h>

typedef uint64_t (*eval_fn)(uint64_t, uint64_t, uint64_t);
typedef uint64_t (*trampoline)(uint64_t, uint64_t, uint64_t, eval_fn);

#if defined(__linux__) && (defined(__x86_64__) || defined(__aarch64__))
#include <fcntl.h>
#include <inttypes.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/mman.h>
#include <unistd.h>

/* Position-independent template. The fourth argument holds the evaluator,
 * leaving its first three arguments unchanged. Preserve the frame chain. */
extern const char bp_perf_start[], bp_perf_end[];
__asm__(".pushsection .text\n"
        ".balign 16\n"
        "bp_perf_start:\n"
#if defined(__x86_64__)
        "endbr64\n"
        "push %rbp\n"
        "mov %rsp, %rbp\n"
        "call *%rcx\n"
        "pop %rbp\n"
        "ret\n"
#else
        "bti c\n"
        "stp x29, x30, [sp, #-16]!\n"
        "mov x29, sp\n"
        "blr x3\n"
        "ldp x29, x30, [sp], #16\n"
        "ret\n"
#endif
        "bp_perf_end:\n"
        ".popsection\n");

struct symbol {
    char *pc;
    pid_t mapped;
    char label[];
};

static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static int fd = -1;
static int watching;
static char *page;
static size_t remaining;

/* Preserve space for ordinary native recursion and error reporting.
 * When the optional frames no longer fit, resume inline VM dispatch. */
int32_t bp_perf_room(uint64_t reserve) {
    static _Thread_local uintptr_t bottom;
    if (!bottom) {
        pthread_attr_t attr;
        void *address;
        size_t size;
        if (pthread_getattr_np(pthread_self(), &attr)) return 0;
        int rc = pthread_attr_getstack(&attr, &address, &size);
        pthread_attr_destroy(&attr);
        if (rc) return 0;
        bottom = (uintptr_t)address;
    }
    uintptr_t here = (uintptr_t)&reserve;
    return here > bottom && here - bottom > reserve + 65536;
}

static void before_fork(void) { pthread_mutex_lock(&lock); }
static void after_fork(void) { pthread_mutex_unlock(&lock); }

static void child_fork(void) {
    if (fd >= 0) close(fd);
    fd = -1;
    after_fork();
}

static int open_map(void) {
    if (fd < 0) {
        char path[64];
        snprintf(path, sizeof(path), "/tmp/perf-%ld.map", (long)getpid());
        fd = open(path, O_CREAT | O_EXCL | O_WRONLY | O_CLOEXEC, 0600);
    }
    return fd < 0 ? -1 : 0;
}

static size_t code_size(void) {
    return (uintptr_t)bp_perf_end - (uintptr_t)bp_perf_start;
}

static int new_page(void) {
    long n = sysconf(_SC_PAGESIZE);
    if (n < 32 || code_size() > 32) return -1;
    char *p = mmap(NULL, (size_t)n, PROT_READ | PROT_WRITE,
                   MAP_ANONYMOUS | MAP_PRIVATE, -1, 0);
    if (p == MAP_FAILED) return -1;
    for (long i = 0; i + 32 <= n; i += 32)
        memcpy(p + i, bp_perf_start, code_size());
    __builtin___clear_cache(p, p + n);
    if (mprotect(p, (size_t)n, PROT_READ | PROT_EXEC) != 0) {
        munmap(p, (size_t)n);
        return -1;
    }
    page = p;
    remaining = (size_t)n / 32;
    return 0;
}

int32_t bp_perf_enable(void) {
    pthread_mutex_lock(&lock);
    if (!watching)
        watching = !pthread_atfork(before_fork, after_fork, child_fork);
    int ok = watching && (remaining || !new_page()) && !open_map();
    pthread_mutex_unlock(&lock);
    return ok ? 0 : -1;
}

uint64_t bp_perf_register(const char *name, size_t n,
                          const char *file, size_t m) {
    if (m > SIZE_MAX - sizeof(struct symbol) - 2 ||
        n > SIZE_MAX - sizeof(struct symbol) - 2 - m) return 0;
    struct symbol *s = malloc(sizeof(*s) + n + m + 2);
    if (!s) return 0;
    if (n) memcpy(s->label, name, n);
    s->label[n] = ':';
    if (m) memcpy(s->label + n + 1, file, m);
    for (size_t i = 0; i < n + m + 1; i++) {
        if (!s->label[i] || s->label[i] == '\n' || s->label[i] == '\r')
            s->label[i] = ' ';
    }
    s->label[n + m + 1] = 0;
    s->mapped = 0;
    pthread_mutex_lock(&lock);
    if (!remaining && new_page()) {
        pthread_mutex_unlock(&lock);
        free(s);
        return 0;
    }
    s->pc = page + 32 * --remaining;
    pthread_mutex_unlock(&lock);
    return (uintptr_t)s;
}

void bp_perf_release(uint64_t slot) {
    free((void *)(uintptr_t)slot);
}

uint64_t bp_perf_run(uint64_t slot, uint64_t handle, uint64_t f,
                     uint64_t mode, eval_fn cb) {
    struct symbol *s = (struct symbol *)(uintptr_t)slot;
    pthread_mutex_lock(&lock);
    pid_t pid = getpid();
    if (s->mapped != pid && !open_map()) {
        if (dprintf(fd, "%" PRIxPTR " %zx py::%s\n",
                    (uintptr_t)s->pc, code_size(), s->label) > 0)
            s->mapped = pid;
    }
    pthread_mutex_unlock(&lock);
    trampoline run;
    memcpy(&run, &s->pc, sizeof(run));
    return run(handle, f, mode, cb);
}
#else
int32_t bp_perf_room(uint64_t reserve) { (void)reserve; return 0; }
int32_t bp_perf_enable(void) { return -1; }
uint64_t bp_perf_register(const char *a, size_t n, const char *b, size_t m) {
    (void)a; (void)n; (void)b; (void)m;
    return 0;
}
void bp_perf_release(uint64_t slot) { (void)slot; }
uint64_t bp_perf_run(uint64_t slot, uint64_t h, uint64_t f,
                     uint64_t mode, eval_fn cb) {
    (void)slot;
    return cb(h, f, mode);
}
#endif
