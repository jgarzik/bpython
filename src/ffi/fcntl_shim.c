#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <signal.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>
#include <sys/file.h>
#include <sys/ioctl.h>
#include <sys/resource.h>
#include <time.h>
#include <unistd.h>

static pthread_t g_main_tid;
static volatile int g_main_tid_set = 0;

static void bp_wake_handler(int sig) {
    (void)sig;
}

static int bp_wake_sig(void) {
#ifdef SIGRTMIN
    return SIGRTMIN + 2;
#else
    return SIGURG;
#endif
}

void bp_signal_init_main(void) {
    g_main_tid = pthread_self();
    g_main_tid_set = 1;
    struct sigaction sa;
    memset(&sa, 0, sizeof(sa));
    sa.sa_handler = bp_wake_handler;
    sigemptyset(&sa.sa_mask);
    sa.sa_flags = 0; /* No SA_RESTART so blocking syscalls return EINTR. */
    sigaction(bp_wake_sig(), &sa, NULL);
}

void bp_signal_wake_main(void) {
    if (g_main_tid_set) {
        pthread_kill(g_main_tid, bp_wake_sig());
    }
}

void bp_raise_default_signal(int32_t sig) {
    signal((int)sig, SIG_DFL);
    sigset_t set;
    sigemptyset(&set);
    sigaddset(&set, (int)sig);
    pthread_sigmask(SIG_UNBLOCK, &set, NULL);
    raise((int)sig);
    _exit(128 + ((int)sig & 0x7f));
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

uint64_t bp_rlimit_thread_cap(uint64_t carrier_limit) {
    struct rlimit rl;
    if (getrlimit(RLIMIT_AS, &rl) == 0 && rl.rlim_cur != RLIM_INFINITY) {
        /* Measured baseline VmSize is ~1.36 GiB (1 GiB World.mem + runtime)
         * and each Blood PoolTasks carrier reserves ~73.1 MiB VmSize
         * (64 MiB per-thread arena + 8 MiB stack). */
        const uint64_t base = 1500ULL * 1024ULL * 1024ULL;
        const uint64_t per_thread = 76ULL * 1024ULL * 1024ULL;
        uint64_t as_cap = (rl.rlim_cur > base)
            ? ((rl.rlim_cur - base) / per_thread) : 4ULL;
        if (as_cap < 1ULL) {
            as_cap = 1ULL;
        }
        if (as_cap < carrier_limit) {
            carrier_limit = as_cap;
        }
    }
    return carrier_limit;
}

int32_t bp_fcntl_int(int32_t fd, int32_t cmd, int32_t arg) {
    return (int32_t)fcntl((int)fd, (int)cmd, (int)arg);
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
    uint8_t empty[1] = {0};
    void *ptr = (len > 0 && buf != NULL) ? (void *)buf : (void *)empty;
    return (int32_t)ioctl((int)fd, (unsigned long)req, ptr);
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
