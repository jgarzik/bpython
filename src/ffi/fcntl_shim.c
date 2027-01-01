#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <math.h>
#ifdef __linux__
#include <linux/futex.h>
#endif
#include <pthread.h>
#include <sched.h>
#include <signal.h>
#include <stdatomic.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>
#include <sys/file.h>
#include <sys/ioctl.h>
#include <sys/resource.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/time.h>
#include <stdlib.h>
#include <time.h>
#include <unistd.h>

_Static_assert(sizeof(pthread_t) <= sizeof(uintptr_t),
    "pthread_t must fit in uintptr_t");

static _Atomic int32_t g_main_os_tid = 0;
static _Atomic int g_main_tid_set = 0;
static _Atomic int g_wake_sig_num = 0;
static _Atomic uint64_t g_shim_sig_pending = 0;
static _Atomic uint64_t g_shim_sig_seq = 0;
static _Atomic uint64_t g_main_wake_seq = 0;
static _Atomic uint32_t g_sig_futex = 0;
static _Atomic int g_sig_wakeup_fd = -1;
static _Atomic int g_sig_wakeup_warn = 1;
static _Atomic int g_sig_wakeup_err = 0;
static pthread_mutex_t g_env_mu = PTHREAD_MUTEX_INITIALIZER;

void bp_env_lock(void) { pthread_mutex_lock(&g_env_mu); }
void bp_env_unlock(void) { pthread_mutex_unlock(&g_env_mu); }
void bp_env_reinit_child(void) { pthread_mutex_init(&g_env_mu, NULL); }

static int bp_wake_sig(void) {
#ifdef SIGRTMIN
    return SIGRTMIN + 2;
#else
    return SIGURG;
#endif
}

static int32_t bp_cur_os_tid(void) {
#ifdef SYS_gettid
    return (int32_t)syscall(SYS_gettid);
#else
    return (int32_t)getpid();
#endif
}

static void bp_wake_handler(int sig) {
    (void)sig;
}

static void bp_alrm_handler(int sig) {
    int saved_errno = errno;
    if (sig < 1 || sig >= 65) {
        errno = saved_errno;
        return;
    }
    atomic_fetch_or_explicit(&g_shim_sig_pending,
        1ULL << (unsigned)(sig - 1), memory_order_release);
    atomic_fetch_add_explicit(&g_shim_sig_seq, 1, memory_order_release);
    int wfd = atomic_load_explicit(&g_sig_wakeup_fd, memory_order_acquire);
    if (wfd >= 0) {
        uint8_t byte = (uint8_t)(sig & 0xFF);
        ssize_t wr = write(wfd, &byte, 1);
        if (wr < 0) {
            int e = errno;
            int warn = atomic_load_explicit(&g_sig_wakeup_warn,
                memory_order_acquire);
            if (warn || (e != EAGAIN && e != EWOULDBLOCK)) {
                atomic_store_explicit(&g_sig_wakeup_err, e,
                    memory_order_release);
            }
        }
    }
    atomic_store_explicit(&g_sig_futex, 1u, memory_order_release);
#if defined(__linux__) && defined(SYS_futex)
    (void)syscall(SYS_futex, (uint32_t *)&g_sig_futex, FUTEX_WAKE_PRIVATE,
        1, NULL, NULL, 0);
#endif
    if (atomic_load_explicit(&g_main_tid_set, memory_order_acquire)) {
        int32_t main_t = atomic_load_explicit(&g_main_os_tid,
            memory_order_acquire);
        int wsig = atomic_load_explicit(&g_wake_sig_num, memory_order_acquire);
        if (main_t > 0 && wsig > 0 && bp_cur_os_tid() != main_t) {
#ifdef SYS_tgkill
            (void)syscall(SYS_tgkill, (int)getpid(), (int)main_t, wsig);
#endif
        }
    }
    errno = saved_errno;
}

/* A synchronous fault cannot safely reenter the VM. Publish a copy
 * before libffi takes control, including across nested callbacks. */
struct bp_fault_stack {
    struct bp_fault_stack *outer;
    size_t length;
    unsigned char text[];
};

static _Thread_local _Atomic(struct bp_fault_stack *) bp_stack;
static _Atomic int bp_fault_fd = -1;
static pthread_mutex_t bp_fault_lock = PTHREAD_MUTEX_INITIALIZER;
static struct sigaction bp_prior_fault;

int32_t bp_fault_push(const uint8_t *data, size_t length) {
    if (length > SIZE_MAX - sizeof(struct bp_fault_stack)) return 0;
    struct bp_fault_stack *frame = malloc(sizeof(*frame) + length);
    if (!frame) return 0;
    frame->outer = atomic_load(&bp_stack);
    frame->length = length;
    memcpy(frame->text, data, length);
    atomic_store(&bp_stack, frame);
    return 1;
}

void bp_fault_pop(void) {
    struct bp_fault_stack *frame = atomic_load(&bp_stack);
    if (frame) {
        atomic_store(&bp_stack, frame->outer);
        free(frame);
    }
}

static void bp_fault_write(int fd, const void *data, size_t length) {
    const unsigned char *p = data;
    while (length) {
        ssize_t n = write(fd, p, length);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) break;
        length -= (size_t)n;
        p += n;
    }
}

static void bp_fatal_signal(int sig) {
    const char msg[] = "Fatal Python error: Segmentation fault\n\n";
    int fd = atomic_load(&bp_fault_fd);
    struct bp_fault_stack *frame = atomic_load(&bp_stack);
    if (fd >= 0) {
        bp_fault_write(fd, msg, sizeof(msg) - 1);
        if (frame) bp_fault_write(fd, frame->text, frame->length);
    }
    /* SA_RESETHAND restored the default disposition on entry. */
    raise(sig);
}

void bp_fault_configure(int32_t fd) {
    pthread_mutex_lock(&bp_fault_lock);
    struct sigaction current;
    if (sigaction(SIGSEGV, NULL, &current) == 0) {
        atomic_store(&bp_fault_fd, fd);
        /* The runtime installs its own crash reporter before Python
         * startup. Preserve that disposition across enable/disable. */
        if (fd >= 0 && current.sa_handler != bp_fatal_signal) {
            struct sigaction action = {0};
            action.sa_handler = bp_fatal_signal;
            sigemptyset(&action.sa_mask);
            action.sa_flags = SA_RESETHAND | SA_NODEFER | SA_ONSTACK;
            sigaction(SIGSEGV, &action, &bp_prior_fault);
        } else if (fd < 0 && current.sa_handler == bp_fatal_signal) {
            sigaction(SIGSEGV, &bp_prior_fault, NULL);
        }
    }
    pthread_mutex_unlock(&bp_fault_lock);
}

int32_t bp_signal_install(int32_t sig, int32_t mode) {
    struct sigaction sa;
    memset(&sa, 0, sizeof(sa));
    if (mode == 0) {
        sa.sa_handler = SIG_DFL;
    } else if (mode == 1) {
        sa.sa_handler = SIG_IGN;
    } else {
        sa.sa_handler = bp_alrm_handler;
    }
    sigemptyset(&sa.sa_mask);
    sa.sa_flags = 0;
    if (sigaction((int)sig, &sa, NULL) != 0) {
        return -1;
    }
    return 0;
}

uint64_t bp_take_shim_signals(void) {
    return atomic_exchange_explicit(&g_shim_sig_pending, 0,
        memory_order_acq_rel);
}

uint64_t bp_peek_shim_signals(void) {
    return atomic_load_explicit(&g_shim_sig_pending, memory_order_acquire);
}

uint64_t bp_shim_signal_seq(void) {
    return atomic_load_explicit(&g_shim_sig_seq, memory_order_acquire);
}

void bp_signal_init_main(void) {
    struct sigaction ign;
    memset(&ign, 0, sizeof(ign));
    ign.sa_handler = SIG_IGN;
    sigemptyset(&ign.sa_mask);
    ign.sa_flags = 0;
#ifdef SIGPIPE
    sigaction(SIGPIPE, &ign, NULL);
#endif
#ifdef SIGXFSZ
    sigaction(SIGXFSZ, &ign, NULL);
#endif
    /* Install default Python SIGINT handler unless inherited as SIG_IGN. */
    struct sigaction prev_int;
    if (sigaction(SIGINT, NULL, &prev_int) == 0 && prev_int.sa_handler != SIG_IGN) {
        struct sigaction si;
        memset(&si, 0, sizeof(si));
        si.sa_handler = bp_alrm_handler;
        sigemptyset(&si.sa_mask);
        si.sa_flags = 0;
        sigaction(SIGINT, &si, NULL);
    }
    int wsig = bp_wake_sig();
    atomic_store_explicit(&g_wake_sig_num, wsig, memory_order_release);
    struct sigaction sa;
    memset(&sa, 0, sizeof(sa));
    sa.sa_handler = bp_wake_handler;
    sigemptyset(&sa.sa_mask);
    sa.sa_flags = 0; /* No SA_RESTART so blocking syscalls return EINTR. */
    sigaction(wsig, &sa, NULL);
    sigset_t set;
    sigemptyset(&set);
    sigaddset(&set, wsig);
    pthread_sigmask(SIG_UNBLOCK, &set, NULL);
    atomic_store_explicit(&g_main_os_tid, bp_cur_os_tid(),
        memory_order_release);
    atomic_store_explicit(&g_main_tid_set, 1, memory_order_release);
}

void bp_signal_update_main_tid(void) {
    atomic_store_explicit(&g_main_os_tid, bp_cur_os_tid(),
        memory_order_release);
    atomic_store_explicit(&g_main_tid_set, 1, memory_order_release);
}

void bp_signal_poke_event(void) {
    atomic_store_explicit(&g_sig_futex, 1u, memory_order_release);
#if defined(__linux__) && defined(SYS_futex)
    (void)syscall(SYS_futex, (uint32_t *)&g_sig_futex, FUTEX_WAKE_PRIVATE,
        1, NULL, NULL, 0);
#endif
}

void bp_signal_wait_event(int32_t timeout_ms) {
    if (atomic_exchange_explicit(&g_sig_futex, 0u, memory_order_acq_rel) != 0u) {
        return;
    }
#if defined(__linux__) && defined(SYS_futex)
    if (timeout_ms < 0) {
        (void)syscall(SYS_futex, (uint32_t *)&g_sig_futex, FUTEX_WAIT_PRIVATE,
            0u, NULL, NULL, 0);
    } else {
        struct timespec ts;
        ts.tv_sec = timeout_ms / 1000;
        ts.tv_nsec = (long)(timeout_ms % 1000) * 1000000L;
        (void)syscall(SYS_futex, (uint32_t *)&g_sig_futex, FUTEX_WAIT_PRIVATE,
            0u, &ts, NULL, 0);
    }
#else
    struct timespec ts;
    int32_t ms = (timeout_ms < 0 || timeout_ms > 5) ? 5 : timeout_ms;
    ts.tv_sec = ms / 1000;
    ts.tv_nsec = (long)(ms % 1000) * 1000000L;
    nanosleep(&ts, NULL);
#endif
}

void bp_signal_set_wakeup_fd(int32_t fd, int32_t warn) {
    atomic_store_explicit(&g_sig_wakeup_warn, warn ? 1 : 0,
        memory_order_release);
    atomic_store_explicit(&g_sig_wakeup_fd, (int)fd, memory_order_release);
}

int32_t bp_take_sig_wakeup_err(void) {
    return (int32_t)atomic_exchange_explicit(&g_sig_wakeup_err, 0,
        memory_order_acq_rel);
}

int64_t bp_gettid(void) {
#ifdef SYS_gettid
    return (int64_t)syscall(SYS_gettid);
#else
    return (int64_t)(uintptr_t)pthread_self();
#endif
}

void bp_block_all_signals(void) {
    sigset_t set;
    sigfillset(&set);
    pthread_sigmask(SIG_SETMASK, &set, NULL);
}

uint64_t bp_signal_wake_seq(void) {
    return atomic_load_explicit(&g_main_wake_seq, memory_order_acquire);
}

int32_t bp_signal_pause(int32_t check_pending, uint64_t seen_wake_seq) {
    if (!check_pending) {
        return (int32_t)pause();
    }
    sigset_t all, old;
    sigfillset(&all);
    sigdelset(&all, SIGSEGV);
    sigdelset(&all, SIGBUS);
    sigdelset(&all, SIGFPE);
    sigdelset(&all, SIGILL);
    if (pthread_sigmask(SIG_BLOCK, &all, &old) != 0) {
        return (int32_t)pause();
    }
    if (atomic_load_explicit(&g_shim_sig_pending, memory_order_acquire) != 0
        || atomic_load_explicit(&g_main_wake_seq, memory_order_acquire)
            != seen_wake_seq) {
        pthread_sigmask(SIG_SETMASK, &old, NULL);
        errno = EINTR;
        return -1;
    }
    int r = sigsuspend(&old);
    int saved = errno;
    pthread_sigmask(SIG_SETMASK, &old, NULL);
    errno = saved;
    return (int32_t)r;
}

int32_t bp_signal_raise(int32_t sig) {
    if (raise((int)sig) != 0) {
        return -1;
    }
    return 0;
}

int32_t bp_kill(int32_t pid, int32_t sig) {
    return (int32_t)kill((pid_t)pid, (int)sig);
}

int64_t bp_pthread_version(uint8_t *buf, size_t len) {
#ifdef _CS_GNU_LIBPTHREAD_VERSION
    if (buf == NULL || len == 0) {
        return 0;
    }
    size_t n = confstr(_CS_GNU_LIBPTHREAD_VERSION, (char *)buf, len);
    if (n == 0) {
        return 0;
    }
    if (n > len) {
        n = len;
    }
    while (n > 0 && buf[n - 1] == 0) {
        n -= 1;
    }
    return (int64_t)n;
#else
    (void)buf; (void)len;
    return 0;
#endif
}

void bp_signal_reset_child(void) {
    atomic_store_explicit(&g_shim_sig_pending, 0, memory_order_release);
    atomic_store_explicit(&g_main_wake_seq, 0, memory_order_release);
    atomic_store_explicit(&g_sig_wakeup_err, 0, memory_order_release);
    atomic_store_explicit(&g_sig_futex, 0u, memory_order_release);
    bp_signal_update_main_tid();
}

void bp_signal_wake_main(void) {
    atomic_fetch_add_explicit(&g_main_wake_seq, 1, memory_order_release);
    if (atomic_load_explicit(&g_main_tid_set, memory_order_acquire)) {
        int32_t main_t = atomic_load_explicit(&g_main_os_tid,
            memory_order_acquire);
        int wsig = atomic_load_explicit(&g_wake_sig_num, memory_order_acquire);
        if (main_t > 0 && wsig > 0) {
#ifdef SYS_tgkill
            (void)syscall(SYS_tgkill, (int)getpid(), (int)main_t, wsig);
#endif
        }
    }
}

void bp_raise_default_signal(int32_t sig) {
    struct sigaction sa;
    memset(&sa, 0, sizeof(sa));
    sa.sa_handler = SIG_DFL;
    sigemptyset(&sa.sa_mask);
    sa.sa_flags = 0;
    sigaction((int)sig, &sa, NULL);
    sigset_t set;
    sigemptyset(&set);
    sigaddset(&set, (int)sig);
    pthread_sigmask(SIG_UNBLOCK, &set, NULL);
    raise((int)sig);
}

int64_t bp_pagesize(void) {
    long ps = sysconf(_SC_PAGESIZE);
    return (ps > 0) ? (int64_t)ps : 4096LL;
}

/* Copies the text of an errno without a NUL. Returns its length. */
int32_t bp_errno_text(int32_t code, uint8_t *out, size_t cap) {
    char buf[256];
    const char *text = strerror_r(code, buf, sizeof(buf));
    size_t len = strlen(text);
    if (len > cap) { len = cap; }
    memcpy(out, text, len);
    return (int32_t)len;
}

int32_t bp_is_arm64(void) {
#if defined(__aarch64__) || defined(_M_ARM64)
    return 1;
#else
    return 0;
#endif
}

int64_t bp_read(int32_t fd, uint8_t *buf, size_t len) {
    return (int64_t)read((int)fd, buf, len);
}

int64_t bp_write(int32_t fd, const uint8_t *buf, size_t len) {
    return (int64_t)write((int)fd, buf, len);
}

int32_t bp_nanosleep(int64_t ns) {
    if (ns <= 0) {
        return 0;
    }
    struct timespec ts;
    ts.tv_sec = (time_t)(ns / 1000000000LL);
    ts.tv_nsec = (long)(ns % 1000000000LL);
    return (int32_t)nanosleep(&ts, NULL);
}

int64_t bp_lseek(int32_t fd, int64_t offset, int32_t whence) {
    return (int64_t)lseek((int)fd, (off_t)offset, (int)whence);
}

static uint64_t bp_read_vmsize_bytes(void) {
    int fd = open("/proc/self/statm", O_RDONLY | O_CLOEXEC);
    if (fd < 0) {
        return 0;
    }
    char buf[128];
    ssize_t n = read(fd, buf, sizeof(buf) - 1);
    close(fd);
    if (n <= 0) {
        return 0;
    }
    buf[n] = '\0';
    uint64_t pages = 0;
    for (ssize_t i = 0; i < n && buf[i] >= '0' && buf[i] <= '9'; i++) {
        pages = pages * 10ULL + (uint64_t)(buf[i] - '0');
    }
    long ps = sysconf(_SC_PAGESIZE);
    return pages * (uint64_t)(ps > 0 ? ps : 4096L);
}

uint64_t bp_physical_memory(void) {
    long pages = sysconf(_SC_PHYS_PAGES);
    if (pages <= 0) { return 0; }
    return (uint64_t)pages * (uint64_t)bp_pagesize();
}

uint64_t bp_address_room(void) {
    struct rlimit rl;
    if (getrlimit(RLIMIT_AS, &rl) != 0 || rl.rlim_cur == RLIM_INFINITY) {
        return UINT64_MAX;
    }
    uint64_t used = bp_read_vmsize_bytes();
    return used < rl.rlim_cur ? (uint64_t)rl.rlim_cur - used : 0;
}

int32_t bp_has_rlimit_as(void) {
    struct rlimit rl;
    if (getrlimit(RLIMIT_AS, &rl) != 0 || rl.rlim_cur == RLIM_INFINITY) {
        return 0;
    }
    return 1;
}

int32_t bp_has_thread_as_headroom(uint64_t next_live_threads,
                                  uint64_t stack_bytes) {
    struct rlimit rl;
    if (getrlimit(RLIMIT_AS, &rl) != 0 || rl.rlim_cur == RLIM_INFINITY) {
        return 1;
    }
    uint64_t lim = (uint64_t)rl.rlim_cur;
    uint64_t eff_stack = (stack_bytes > 0)
        ? stack_bytes : (8ULL * 1024ULL * 1024ULL);
    /* Measured on Blood v0.0.25: ~1,120 MiB baseline (1 GiB World.mem +
     * main + bp-signal + bp-reaper) and ~66 MiB per Blood OS thread
     * (64 MiB per-thread arena + guard/overhead) plus stack_bytes. */
    const uint64_t per_arena = 66ULL * 1024ULL * 1024ULL;
    if (eff_stack > UINT64_MAX - per_arena) {
        return 0;
    }
    uint64_t per_thread = per_arena + eff_stack;
    const uint64_t base_and_margin = 1372ULL * 1024ULL * 1024ULL;
    if (lim <= base_and_margin) {
        return 0;
    }
    if (next_live_threads > (lim - base_and_margin) / per_thread) {
        return 0;
    }
    uint64_t vm = bp_read_vmsize_bytes();
    const uint64_t live_margin = 128ULL * 1024ULL * 1024ULL;
    if (vm > 0) {
        if (per_thread > UINT64_MAX - live_margin
            || vm > lim
            || (lim - vm) < per_thread + live_margin) {
            return 0;
        }
    }
    return 1;
}

int32_t bp_fcntl_int(int32_t fd, int32_t cmd, int64_t arg) {
    return (int32_t)fcntl((int)fd, (int)cmd, (long)arg);
}

int32_t bp_fcntl_buf(int32_t fd, int32_t cmd, uint8_t *buf, size_t len) {
    _Alignas(8) uint8_t tmp[1024];
    if (len > sizeof(tmp)) {
        errno = EINVAL;
        return -1;
    }
    memset(tmp, 0, sizeof(tmp));
    if (len > 0 && buf != NULL) {
        memcpy(tmp, buf, len);
    }
    int r = fcntl((int)fd, (int)cmd, tmp);
    if (r >= 0 && len > 0 && buf != NULL) {
        memcpy(buf, tmp, len);
    }
    return (int32_t)r;
}

int32_t bp_ioctl_int(int32_t fd, uint64_t req, int32_t arg) {
    return (int32_t)ioctl((int)fd, (unsigned long)req, (int)arg);
}

int32_t bp_ioctl_buf(int32_t fd, uint64_t req, uint8_t *buf, size_t len) {
    _Alignas(8) uint8_t tmp[1024];
    if (len <= sizeof(tmp)) {
        memset(tmp, 0, sizeof(tmp));
        if (len > 0 && buf != NULL) {
            memcpy(tmp, buf, len);
        }
        int r = ioctl((int)fd, (unsigned long)req, tmp);
        if (r >= 0 && len > 0 && buf != NULL) {
            memcpy(buf, tmp, len);
        }
        return (int32_t)r;
    }
    return (int32_t)ioctl((int)fd, (unsigned long)req, (void *)buf);
}

int32_t bp_flock(int32_t fd, int32_t op) {
    return (int32_t)flock((int)fd, (int)op);
}

int32_t bp_lockf(int32_t fd, int32_t fcmd, int32_t ltype, int32_t whence,
                 int64_t start, int64_t len) {
    struct flock fl;
    memset(&fl, 0, sizeof(fl));
    fl.l_type = (short)ltype;
    fl.l_whence = (short)whence;
    fl.l_start = (off_t)start;
    fl.l_len = (off_t)len;
    return (int32_t)fcntl((int)fd, (int)fcmd, &fl);
}

int32_t bp_chdir(const uint8_t *path, size_t len) {
    char buf[4096];
    if (len >= sizeof(buf)) { errno = ENAMETOOLONG; return -1; }
    if (len > 0 && path != NULL) {
        memcpy(buf, path, len);
    }
    buf[len] = '\0';
    return (int32_t)chdir(buf);
}

int32_t bp_fchdir(int32_t fd) {
    return (int32_t)fchdir((int)fd);
}

int32_t bp_setenv(const uint8_t *k, size_t klen, const uint8_t *v, size_t vlen) {
    char *kb = (char *)malloc(klen + 1);
    char *vb = (char *)malloc(vlen + 1);
    if (!kb || !vb) { free(kb); free(vb); errno = ENOMEM; return -1; }
    if (klen > 0 && k != NULL) { memcpy(kb, k, klen); }
    kb[klen] = '\0';
    if (vlen > 0 && v != NULL) { memcpy(vb, v, vlen); }
    vb[vlen] = '\0';
    pthread_mutex_lock(&g_env_mu);
    int r = setenv(kb, vb, 1);
    int saved = errno;
    pthread_mutex_unlock(&g_env_mu);
    free(kb); free(vb);
    errno = saved;
    return (int32_t)r;
}

int64_t bp_getenv(const uint8_t *k, size_t klen, uint8_t *out, size_t cap) {
    if (klen == 0 || k[klen - 1] != '\0') { return -1; }
    pthread_mutex_lock(&g_env_mu);
    const char *value = getenv((const char *)k);
    size_t len = value != NULL ? strlen(value) : 0;
    if (len > 0) { memcpy(out, value, len < cap ? len : cap); }
    pthread_mutex_unlock(&g_env_mu);
    return value != NULL ? (int64_t)len : -1;
}

int64_t bp_environ(uint8_t *out, size_t cap) {
    size_t total = 0;
    pthread_mutex_lock(&g_env_mu);
    for (char **e = environ; e != NULL && *e != NULL; e++) {
        size_t len = strlen(*e) + 1;
        if (total + len <= cap) { memcpy(out + total, *e, len); }
        total += len;
    }
    pthread_mutex_unlock(&g_env_mu);
    return (int64_t)total;
}

int32_t bp_unsetenv(const uint8_t *k, size_t klen) {
    char *kb = (char *)malloc(klen + 1);
    if (!kb) { errno = ENOMEM; return -1; }
    if (klen > 0 && k != NULL) { memcpy(kb, k, klen); }
    kb[klen] = '\0';
    pthread_mutex_lock(&g_env_mu);
    int r = unsetenv(kb);
    int saved = errno;
    pthread_mutex_unlock(&g_env_mu);
    free(kb);
    errno = saved;
    return (int32_t)r;
}

/* The kernel rejects the negative tv_usec of a negative time. */
static struct timeval us_to_timeval(int64_t us) {
    struct timeval tv = {
        .tv_sec = (time_t)(us / 1000000),
        .tv_usec = (suseconds_t)(us % 1000000),
    };
    return tv;
}

/* Sets a timer to microseconds. Stores the old value and interval in
 * seconds. */
int32_t bp_setitimer(int32_t which, int64_t value, int64_t interval,
                     double *out_old, size_t out_len) {
    struct itimerval nv = {
        .it_value = us_to_timeval(value),
        .it_interval = us_to_timeval(interval),
    };
    struct itimerval ov = { 0 };
    int r = setitimer((int)which, &nv, &ov);
    if (r == 0 && out_old != NULL && out_len >= 2) {
        out_old[0] = (double)ov.it_value.tv_sec + (double)ov.it_value.tv_usec * 1e-6;
        out_old[1] = (double)ov.it_interval.tv_sec + (double)ov.it_interval.tv_usec * 1e-6;
    }
    return (int32_t)r;
}

int32_t bp_getitimer(int32_t which, double *out_cur, size_t out_len) {
    struct itimerval ov;
    memset(&ov, 0, sizeof(ov));
    int r = getitimer((int)which, &ov);
    if (r == 0 && out_cur != NULL && out_len >= 2) {
        out_cur[0] = (double)ov.it_value.tv_sec + (double)ov.it_value.tv_usec * 1e-6;
        out_cur[1] = (double)ov.it_interval.tv_sec + (double)ov.it_interval.tv_usec * 1e-6;
    }
    return (int32_t)r;
}

uint32_t bp_alarm(uint32_t secs) {
    return (uint32_t)alarm((unsigned int)secs);
}

int32_t bp_siginterrupt(int32_t sig, int32_t flag) {
    struct sigaction sa;
    if (sigaction((int)sig, NULL, &sa) != 0) {
        return -1;
    }
    if (flag) {
        sa.sa_flags &= ~SA_RESTART;
    } else {
        sa.sa_flags |= SA_RESTART;
    }
    return (int32_t)sigaction((int)sig, &sa, NULL);
}

int32_t bp_getrlimit(int32_t res, int64_t *out, size_t out_len) {
    struct rlimit rl;
    if (getrlimit((int)res, &rl) != 0) { return -1; }
    if (out != NULL && out_len >= 2) {
        out[0] = (rl.rlim_cur == RLIM_INFINITY) ? -1LL : (int64_t)rl.rlim_cur;
        out[1] = (rl.rlim_max == RLIM_INFINITY) ? -1LL : (int64_t)rl.rlim_max;
    }
    return 0;
}

int32_t bp_setrlimit(int32_t res, int64_t soft, int64_t hard) {
    if (soft < -1 || hard < -1) {
        errno = EINVAL;
        return -1;
    }
    struct rlimit rl;
    rl.rlim_cur = (soft == -1) ? RLIM_INFINITY : (rlim_t)soft;
    rl.rlim_max = (hard == -1) ? RLIM_INFINITY : (rlim_t)hard;
    return (int32_t)setrlimit((int)res, &rl);
}

int32_t bp_prlimit(int32_t pid, int32_t res, int32_t has_new,
                   int64_t soft, int64_t hard,
                   int64_t *out, size_t out_len) {
    struct rlimit new_rl;
    struct rlimit old_rl;
    const struct rlimit *new_p = NULL;
    if (has_new) {
        new_rl.rlim_cur = (soft == -1) ? RLIM_INFINITY : (rlim_t)soft;
        new_rl.rlim_max = (hard == -1) ? RLIM_INFINITY : (rlim_t)hard;
        new_p = &new_rl;
    }
    if (prlimit((pid_t)pid, (int)res, new_p, &old_rl) != 0) {
        return -1;
    }
    if (out != NULL && out_len >= 2) {
        out[0] = (old_rl.rlim_cur == RLIM_INFINITY) ? -1LL : (int64_t)old_rl.rlim_cur;
        out[1] = (old_rl.rlim_max == RLIM_INFINITY) ? -1LL : (int64_t)old_rl.rlim_max;
    }
    return 0;
}

int32_t bp_getrusage(int32_t who, int64_t *out, size_t out_len) {
    struct rusage ru;
    if (getrusage((int)who, &ru) != 0) { return -1; }
    if (out != NULL && out_len >= 18) {
        out[0] = (int64_t)ru.ru_utime.tv_sec;
        out[1] = (int64_t)ru.ru_utime.tv_usec;
        out[2] = (int64_t)ru.ru_stime.tv_sec;
        out[3] = (int64_t)ru.ru_stime.tv_usec;
        out[4] = (int64_t)ru.ru_maxrss;
        out[5] = (int64_t)ru.ru_ixrss;
        out[6] = (int64_t)ru.ru_idrss;
        out[7] = (int64_t)ru.ru_isrss;
        out[8] = (int64_t)ru.ru_minflt;
        out[9] = (int64_t)ru.ru_majflt;
        out[10] = (int64_t)ru.ru_nswap;
        out[11] = (int64_t)ru.ru_inblock;
        out[12] = (int64_t)ru.ru_oublock;
        out[13] = (int64_t)ru.ru_msgsnd;
        out[14] = (int64_t)ru.ru_msgrcv;
        out[15] = (int64_t)ru.ru_nsignals;
        out[16] = (int64_t)ru.ru_nvcsw;
        out[17] = (int64_t)ru.ru_nivcsw;
    }
    return 0;
}

int32_t bp_dup_cloexec(int32_t fd) {
    int r = fcntl((int)fd, F_DUPFD_CLOEXEC, 0);
    return (int32_t)r;
}

int32_t bp_dup2_inh(int32_t fd, int32_t fd2, int32_t inheritable) {
    int r;
    do {
        if (inheritable) {
            r = dup2((int)fd, (int)fd2);
        } else {
            r = dup3((int)fd, (int)fd2, O_CLOEXEC);
        }
    } while (r < 0 && errno == EINTR);
    return (int32_t)r;
}

int32_t bp_fchown(int32_t fd, int64_t uid, int64_t gid) {
    if (uid < -1 || uid > 0xFFFFFFFFLL || gid < -1 || gid > 0xFFFFFFFFLL) {
        errno = EINVAL;
        return -1;
    }
    return (int32_t)fchown((int)fd, (uid_t)uid, (gid_t)gid);
}

int32_t bp_getpriority(int32_t which, int64_t who, int32_t *out, size_t out_len) {
    errno = 0;
    int r = getpriority((int)which, (id_t)who);
    if (r == -1 && errno != 0) { return -1; }
    if (out != NULL && out_len >= 1) { out[0] = (int32_t)r; }
    return 0;
}

int32_t bp_setpriority(int32_t which, int64_t who, int32_t prio) {
    return (int32_t)setpriority((int)which, (id_t)who, (int)prio);
}

int32_t bp_getpgid(int32_t pid) {
    return (int32_t)getpgid((pid_t)pid);
}

int32_t bp_getpgrp(void) {
    return (int32_t)getpgrp();
}

int32_t bp_sched_getaffinity(int32_t pid, int32_t *out, size_t cap) {
    cpu_set_t set;
    CPU_ZERO(&set);
    if (sched_getaffinity((pid_t)pid, sizeof(set), &set) != 0) { return -1; }
    size_t n = 0;
    for (int cpu = 0; cpu < CPU_SETSIZE; cpu++) {
        if (CPU_ISSET(cpu, &set)) {
            if (out != NULL && n < cap) { out[n] = (int32_t)cpu; }
            n++;
        }
    }
    return (int32_t)n;
}

int32_t bp_sched_setaffinity(int32_t pid, const int32_t *cpus, size_t n) {
    cpu_set_t set;
    CPU_ZERO(&set);
    for (size_t i = 0; i < n; i++) {
        int c = (int)cpus[i];
        if (c < 0 || c >= CPU_SETSIZE) {
            errno = EINVAL;
            return -1;
        }
        CPU_SET(c, &set);
    }
    return (int32_t)sched_setaffinity((pid_t)pid, sizeof(set), &set);
}

int32_t bp_sched_setparam(int32_t pid, int32_t prio) {
    struct sched_param sp;
    memset(&sp, 0, sizeof(sp));
    sp.sched_priority = (int)prio;
    return (int32_t)sched_setparam((pid_t)pid, &sp);
}

int32_t bp_sched_getparam(int32_t pid, int32_t *out, size_t cap) {
    struct sched_param sp;
    memset(&sp, 0, sizeof(sp));
    if (sched_getparam((pid_t)pid, &sp) != 0) { return -1; }
    if (out != NULL && cap >= 1) { out[0] = (int32_t)sp.sched_priority; }
    return 0;
}

int32_t bp_pthread_sigmask(int32_t how, uint64_t in_mask, uint64_t *out,
    size_t out_len) {
    sigset_t set, old;
    sigemptyset(&set);
    sigemptyset(&old);
    for (int s = 1; s < 65; s++) {
        if ((in_mask & (1ULL << (unsigned)(s - 1))) != 0) {
            sigaddset(&set, s);
        }
    }
    int rc = pthread_sigmask((int)how, &set, &old);
    if (rc != 0) {
        errno = rc;
        return -1;
    }
    uint64_t om = 0;
    for (int s = 1; s < 65; s++) {
        if (sigismember(&old, s) == 1) {
            om |= (1ULL << (unsigned)(s - 1));
        }
    }
    if (out != NULL && out_len >= 1) { out[0] = om; }
    return 0;
}

int32_t bp_sigpending(uint64_t *out, size_t out_len) {
    sigset_t set;
    sigemptyset(&set);
    if (sigpending(&set) != 0) { return -1; }
    uint64_t m = 0;
    for (int s = 1; s < 65; s++) {
        if (sigismember(&set, s) == 1) {
            m |= (1ULL << (unsigned)(s - 1));
        }
    }
    if (out != NULL && out_len >= 1) { out[0] = m; }
    return 0;
}

uint64_t bp_pthread_self(void) {
    return (uint64_t)(uintptr_t)pthread_self();
}

int32_t bp_pthread_kill(uint64_t tid, int32_t sig) {
    int rc = pthread_kill((pthread_t)(uintptr_t)tid, (int)sig);
    if (rc != 0) {
        errno = rc;
        return -1;
    }
    return 0;
}

static void bp_mask_to_sigset(uint64_t mask, sigset_t *set) {
    sigemptyset(set);
    for (int s = 1; s < 65; s++) {
        if ((mask & (1ULL << (unsigned)(s - 1))) != 0) {
            sigaddset(set, s);
        }
    }
}

static void bp_fill_siginfo(const siginfo_t *si, int64_t *out7, size_t len) {
    if (out7 == NULL || len < 7) { return; }
    out7[0] = (int64_t)si->si_signo;
    out7[1] = (int64_t)si->si_code;
    out7[2] = (int64_t)si->si_errno;
    out7[3] = (int64_t)si->si_pid;
    out7[4] = (int64_t)si->si_uid;
    out7[5] = (int64_t)si->si_status;
    out7[6] = (int64_t)si->si_band;
}

int32_t bp_sigwait(uint64_t mask, int32_t *out_sig, size_t out_len) {
    sigset_t set;
    bp_mask_to_sigset(mask, &set);
    int sig = 0;
    int rc = sigwait(&set, &sig);
    if (rc != 0) {
        errno = rc;
        return -1;
    }
    if (out_sig != NULL && out_len >= 1) { out_sig[0] = (int32_t)sig; }
    return 0;
}

int32_t bp_sigwaitinfo(uint64_t mask, int64_t *out7, size_t out_len) {
    sigset_t set;
    bp_mask_to_sigset(mask, &set);
    siginfo_t si;
    memset(&si, 0, sizeof(si));
    int rc = sigwaitinfo(&set, &si);
    if (rc < 0) { return -1; }
    bp_fill_siginfo(&si, out7, out_len);
    return 0;
}

int32_t bp_sigtimedwait(uint64_t mask, int64_t sec, int64_t nsec,
    int64_t *out7, size_t out_len) {
    sigset_t set;
    bp_mask_to_sigset(mask, &set);
    struct timespec ts;
    ts.tv_sec = (time_t)sec;
    ts.tv_nsec = (long)nsec;
    siginfo_t si;
    memset(&si, 0, sizeof(si));
    int rc = sigtimedwait(&set, &si, &ts);
    if (rc < 0) {
        if (errno == EAGAIN) { return 1; }
        return -1;
    }
    bp_fill_siginfo(&si, out7, out_len);
    return 0;
}

int32_t bp_pidfd_send_signal(int32_t pidfd, int32_t sig, uint32_t flags) {
#ifdef SYS_pidfd_send_signal
    long r = syscall(SYS_pidfd_send_signal, (int)pidfd, (int)sig, NULL,
        (unsigned int)flags);
    return (int32_t)r;
#else
    (void)pidfd; (void)sig; (void)flags;
    errno = ENOSYS;
    return -1;
#endif
}

int32_t bp_pidfd_open(int32_t pid, uint32_t flags) {
#ifdef SYS_pidfd_open
    long r = syscall(SYS_pidfd_open, (pid_t)pid, (unsigned int)flags);
    return (int32_t)r;
#else
    (void)pid; (void)flags;
    errno = ENOSYS;
    return -1;
#endif
}

uint32_t bp_getuid(void) { return (uint32_t)getuid(); }
uint32_t bp_getgid(void) { return (uint32_t)getgid(); }
int32_t bp_getppid(void) { return (int32_t)getppid(); }

int32_t bp_pthread_getcpuclockid(uint64_t tid, int64_t *out_cid, size_t len) {
    clockid_t cid = 0;
    int rc = pthread_getcpuclockid((pthread_t)(uintptr_t)tid, &cid);
    if (rc != 0) {
        errno = rc;
        return -1;
    }
    if (out_cid != NULL && len >= 1) {
        out_cid[0] = (int64_t)cid;
    }
    return 0;
}

double bp_cos(double x) { return cos(x); }
double bp_sin(double x) { return sin(x); }
double bp_exp2(double x) { return exp2(x); }
double bp_atanh(double x) { return atanh(x); }
double bp_cbrt(double x) { return cbrt(x); }
double bp_erf(double x) { return erf(x); }
double bp_pow(double x, double y) { return pow(x, y); }
double bp_log(double x) { return log(x); }
double bp_log2(double x) { return log2(x); }
double bp_log10(double x) { return log10(x); }
double bp_acosh(double x) { return acosh(x); }
double bp_log1p(double x) { return log1p(x); }
double bp_atan2(double y, double x) { return atan2(y, x); }
double bp_asinh(double x) { return asinh(x); }
double bp_exp(double x) { return exp(x); }
double bp_cosh(double x) { return cosh(x); }
double bp_sinh(double x) { return sinh(x); }
double bp_tan(double x) { return tan(x); }
double bp_tanh(double x) { return tanh(x); }
double bp_hypot(double x, double y) { return hypot(x, y); }
