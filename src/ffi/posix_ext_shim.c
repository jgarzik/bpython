#define _GNU_SOURCE
#include <arpa/inet.h>
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <grp.h>
#include <netinet/in.h>
#include <poll.h>
#include <pthread.h>
#include <pwd.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/epoll.h>
#include <sys/ioctl.h>
#include <sys/select.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/statvfs.h>
#include <sys/times.h>
#include <sys/uio.h>
#include <sys/un.h>
#include <sys/utsname.h>
#include <sys/wait.h>
#include <time.h>
#include <dlfcn.h>
#include <limits.h>
#include <langinfo.h>
#include <libintl.h>
#include <locale.h>
#include <sched.h>
#include <semaphore.h>
#include <stdio.h>
#include <spawn.h>
#include <sysexits.h>
#include <syslog.h>
#include <sys/eventfd.h>
#include <sys/mman.h>
#include <linux/memfd.h>
#include <sys/random.h>
#include <sys/resource.h>
#include <sys/sendfile.h>
#include <sys/syscall.h>
#include <sys/sysmacros.h>
#include <sys/xattr.h>
#include <termios.h>
#include <unistd.h>

extern char **environ;

static pthread_mutex_t g_pw_mu = PTHREAD_MUTEX_INITIALIZER;
extern void bp_env_lock(void);
extern void bp_env_unlock(void);
extern void bp_env_reinit_child(void);
extern void bp_signal_reset_child(void);
static pthread_mutex_t g_gr_mu = PTHREAD_MUTEX_INITIALIZER;
static pthread_mutex_t g_syslog_mu = PTHREAD_MUTEX_INITIALIZER;
static pthread_mutex_t g_locale_mu = PTHREAD_MUTEX_INITIALIZER;
static char *g_syslog_ident = NULL;
static int g_syslog_open = 0;

/* ---- helpers for packing NUL-separated strings into caller buffer ---- */

static int bp_pack_str(uint8_t *buf, size_t cap, size_t *pos, const char *s) {
    const char *src = (s != NULL) ? s : "";
    size_t n = strlen(src);
    if (*pos + n + 1 > cap) {
        return -1;
    }
    if (n > 0) {
        memcpy(buf + *pos, src, n);
    }
    buf[*pos + n] = '\0';
    *pos += n + 1;
    return 0;
}

/* ---- pwd -------------------------------------------------------------- */

static int32_t bp_pack_passwd(const struct passwd *pw, uint8_t *out,
    size_t out_cap, uint32_t *ids_out, size_t ids_cap) {
    if (ids_out != NULL && ids_cap >= 2) {
        ids_out[0] = (uint32_t)pw->pw_uid;
        ids_out[1] = (uint32_t)pw->pw_gid;
    }
    size_t pos = 0;
    if (bp_pack_str(out, out_cap, &pos, pw->pw_name) != 0
        || bp_pack_str(out, out_cap, &pos, pw->pw_passwd) != 0
        || bp_pack_str(out, out_cap, &pos, pw->pw_gecos) != 0
        || bp_pack_str(out, out_cap, &pos, pw->pw_dir) != 0
        || bp_pack_str(out, out_cap, &pos, pw->pw_shell) != 0) {
        errno = ERANGE;
        return -1;
    }
    return (int32_t)pos;
}

/* Returns bytes written to `out` (5 NUL-terminated strings), 0 if not found,
 * or -1 with errno set on error. */
int32_t bp_getpwuid(uint32_t uid, uint8_t *out, size_t out_cap,
    uint32_t *ids_out, size_t ids_cap) {
    size_t bufsz = 4096;
    for (;;) {
        char *tmp = (char *)malloc(bufsz);
        if (!tmp) { errno = ENOMEM; return -1; }
        struct passwd pw;
        struct passwd *res = NULL;
        int rc = getpwuid_r((uid_t)uid, &pw, tmp, bufsz, &res);
        if (rc == ERANGE && bufsz < 1048576) {
            free(tmp);
            bufsz *= 2;
            continue;
        }
        if (rc != 0) {
            free(tmp);
            errno = rc;
            return -1;
        }
        if (res == NULL) {
            free(tmp);
            return 0;
        }
        int32_t n = bp_pack_passwd(res, out, out_cap, ids_out, ids_cap);
        free(tmp);
        return n;
    }
}

int32_t bp_getpwnam(const uint8_t *name, size_t nlen, uint8_t *out,
    size_t out_cap, uint32_t *ids_out, size_t ids_cap) {
    char *nb = (char *)malloc(nlen + 1);
    if (!nb) { errno = ENOMEM; return -1; }
    if (nlen > 0 && name != NULL) { memcpy(nb, name, nlen); }
    nb[nlen] = '\0';
    size_t bufsz = 4096;
    for (;;) {
        char *tmp = (char *)malloc(bufsz);
        if (!tmp) { free(nb); errno = ENOMEM; return -1; }
        struct passwd pw;
        struct passwd *res = NULL;
        int rc = getpwnam_r(nb, &pw, tmp, bufsz, &res);
        if (rc == ERANGE && bufsz < 1048576) {
            free(tmp);
            bufsz *= 2;
            continue;
        }
        if (rc != 0) {
            free(tmp);
            free(nb);
            errno = rc;
            return -1;
        }
        if (res == NULL) {
            free(tmp);
            free(nb);
            return 0;
        }
        int32_t n = bp_pack_passwd(res, out, out_cap, ids_out, ids_cap);
        free(tmp);
        free(nb);
        return n;
    }
}

/* Packs all passwd entries into `out`:
 *   [u32 uid, u32 gid, 5 NUL-terminated strings] repeated.
 * Returns total bytes written, or -2 if buffer too small (caller grows). */
int32_t bp_getpwall(uint8_t *out, size_t out_cap) {
    pthread_mutex_lock(&g_pw_mu);
    setpwent();
    size_t pos = 0;
    int overflow = 0;
    struct passwd *pw = NULL;
    while ((pw = getpwent()) != NULL) {
        if (pos + 8 > out_cap) { overflow = 1; break; }
        uint32_t uid = (uint32_t)pw->pw_uid;
        uint32_t gid = (uint32_t)pw->pw_gid;
        memcpy(out + pos, &uid, 4);
        memcpy(out + pos + 4, &gid, 4);
        pos += 8;
        if (bp_pack_str(out, out_cap, &pos, pw->pw_name) != 0
            || bp_pack_str(out, out_cap, &pos, pw->pw_passwd) != 0
            || bp_pack_str(out, out_cap, &pos, pw->pw_gecos) != 0
            || bp_pack_str(out, out_cap, &pos, pw->pw_dir) != 0
            || bp_pack_str(out, out_cap, &pos, pw->pw_shell) != 0) {
            overflow = 1;
            break;
        }
    }
    endpwent();
    pthread_mutex_unlock(&g_pw_mu);
    if (overflow) { return -2; }
    return (int32_t)pos;
}

/* ---- grp -------------------------------------------------------------- */

/* Packs a single group: [u32 gid, u32 nmem, name\0, passwd\0, m0\0, ...]. */
static int bp_pack_group(const struct group *gr, uint8_t *out, size_t out_cap,
    size_t *pos) {
    uint32_t nmem = 0;
    if (gr->gr_mem != NULL) {
        while (gr->gr_mem[nmem] != NULL) { nmem++; }
    }
    if (*pos + 8 > out_cap) { return -1; }
    uint32_t gid = (uint32_t)gr->gr_gid;
    memcpy(out + *pos, &gid, 4);
    memcpy(out + *pos + 4, &nmem, 4);
    *pos += 8;
    if (bp_pack_str(out, out_cap, pos, gr->gr_name) != 0
        || bp_pack_str(out, out_cap, pos, gr->gr_passwd) != 0) {
        return -1;
    }
    for (uint32_t i = 0; i < nmem; i++) {
        if (bp_pack_str(out, out_cap, pos, gr->gr_mem[i]) != 0) {
            return -1;
        }
    }
    return 0;
}

/* Returns bytes written, 0 if not found, -2 if buffer too small, -1 on error. */
int32_t bp_getgrgid(uint32_t gid, uint8_t *out, size_t out_cap) {
    size_t bufsz = 4096;
    for (;;) {
        char *tmp = (char *)malloc(bufsz);
        if (!tmp) { errno = ENOMEM; return -1; }
        struct group gr;
        struct group *res = NULL;
        int rc = getgrgid_r((gid_t)gid, &gr, tmp, bufsz, &res);
        if (rc == ERANGE && bufsz < 1048576) {
            free(tmp);
            bufsz *= 2;
            continue;
        }
        if (rc != 0) {
            free(tmp);
            errno = rc;
            return -1;
        }
        if (res == NULL) {
            free(tmp);
            return 0;
        }
        size_t pos = 0;
        int pr = bp_pack_group(res, out, out_cap, &pos);
        free(tmp);
        if (pr != 0) { errno = ERANGE; return -1; }
        return (int32_t)pos;
    }
}

int32_t bp_getgrnam(const uint8_t *name, size_t nlen, uint8_t *out,
    size_t out_cap) {
    char *nb = (char *)malloc(nlen + 1);
    if (!nb) { errno = ENOMEM; return -1; }
    if (nlen > 0 && name != NULL) { memcpy(nb, name, nlen); }
    nb[nlen] = '\0';
    size_t bufsz = 4096;
    for (;;) {
        char *tmp = (char *)malloc(bufsz);
        if (!tmp) { free(nb); errno = ENOMEM; return -1; }
        struct group gr;
        struct group *res = NULL;
        int rc = getgrnam_r(nb, &gr, tmp, bufsz, &res);
        if (rc == ERANGE && bufsz < 1048576) {
            free(tmp);
            bufsz *= 2;
            continue;
        }
        if (rc != 0) {
            free(tmp);
            free(nb);
            errno = rc;
            return -1;
        }
        if (res == NULL) {
            free(tmp);
            free(nb);
            return 0;
        }
        size_t pos = 0;
        int pr = bp_pack_group(res, out, out_cap, &pos);
        free(tmp);
        free(nb);
        if (pr != 0) { errno = ERANGE; return -1; }
        return (int32_t)pos;
    }
}

int32_t bp_getgrall(uint8_t *out, size_t out_cap) {
    pthread_mutex_lock(&g_gr_mu);
    setgrent();
    size_t pos = 0;
    int overflow = 0;
    struct group *gr = NULL;
    while ((gr = getgrent()) != NULL) {
        if (bp_pack_group(gr, out, out_cap, &pos) != 0) {
            overflow = 1;
            break;
        }
    }
    endgrent();
    pthread_mutex_unlock(&g_gr_mu);
    if (overflow) { return -2; }
    return (int32_t)pos;
}

/* ---- syslog ----------------------------------------------------------- */

void bp_openlog(const uint8_t *ident, size_t ilen, int32_t logopt,
    int32_t facility) {
    char *copy = NULL;
    if (ident != NULL && ilen > 0) {
        copy = (char *)malloc(ilen + 1);
        if (copy != NULL) {
            memcpy(copy, ident, ilen);
            copy[ilen] = '\0';
        }
    }
    pthread_mutex_lock(&g_syslog_mu);
    char *old = g_syslog_ident;
    g_syslog_ident = copy;
    openlog(g_syslog_ident, (int)logopt, (int)facility);
    g_syslog_open = 1;
    pthread_mutex_unlock(&g_syslog_mu);
    free(old);
}

int32_t bp_syslog_is_open(void) {
    pthread_mutex_lock(&g_syslog_mu);
    int r = g_syslog_open;
    pthread_mutex_unlock(&g_syslog_mu);
    return (int32_t)r;
}

void bp_syslog(int32_t pri, const uint8_t *msg, size_t mlen) {
    char *copy = (char *)malloc(mlen + 1);
    if (!copy) { return; }
    if (mlen > 0 && msg != NULL) { memcpy(copy, msg, mlen); }
    copy[mlen] = '\0';
    pthread_mutex_lock(&g_syslog_mu);
    syslog((int)pri, "%s", copy);
    pthread_mutex_unlock(&g_syslog_mu);
    free(copy);
}

void bp_closelog(void) {
    pthread_mutex_lock(&g_syslog_mu);
    closelog();
    g_syslog_open = 0;
    char *old = g_syslog_ident;
    g_syslog_ident = NULL;
    pthread_mutex_unlock(&g_syslog_mu);
    free(old);
}

int32_t bp_setlogmask(int32_t maskpri) {
    pthread_mutex_lock(&g_syslog_mu);
    int r = setlogmask((int)maskpri);
    pthread_mutex_unlock(&g_syslog_mu);
    return (int32_t)r;
}

/* ---- termios ---------------------------------------------------------- */

int32_t bp_tcgetattr(int32_t fd, uint64_t *flags6, size_t fcap,
    uint8_t *cc_out, size_t cccap) {
    struct termios mode;
    if (tcgetattr((int)fd, &mode) != 0) { return -1; }
    if (flags6 != NULL && fcap >= 6) {
        flags6[0] = (uint64_t)mode.c_iflag;
        flags6[1] = (uint64_t)mode.c_oflag;
        flags6[2] = (uint64_t)mode.c_cflag;
        flags6[3] = (uint64_t)mode.c_lflag;
        flags6[4] = (uint64_t)cfgetispeed(&mode);
        flags6[5] = (uint64_t)cfgetospeed(&mode);
    }
    size_t n = (size_t)NCCS;
    if (n > cccap) { n = cccap; }
    if (cc_out != NULL && n > 0) {
        memcpy(cc_out, mode.c_cc, n);
    }
    return (int32_t)NCCS;
}

int32_t bp_tcsetattr(int32_t fd, int32_t when, const uint64_t *flags6,
    size_t fcap, const uint8_t *cc_in, size_t cclen) {
    if (flags6 == NULL || fcap < 6 || cc_in == NULL || cclen < (size_t)NCCS) {
        errno = EINVAL;
        return -1;
    }
    struct termios mode;
    if (tcgetattr((int)fd, &mode) != 0) { return -1; }
    mode.c_iflag = (tcflag_t)flags6[0];
    mode.c_oflag = (tcflag_t)flags6[1];
    mode.c_cflag = (tcflag_t)flags6[2];
    mode.c_lflag = (tcflag_t)flags6[3];
    if (cfsetispeed(&mode, (speed_t)flags6[4]) != 0) { return -1; }
    if (cfsetospeed(&mode, (speed_t)flags6[5]) != 0) { return -1; }
    memcpy(mode.c_cc, cc_in, (size_t)NCCS);
    return (int32_t)tcsetattr((int)fd, (int)when, &mode);
}

int32_t bp_tcdrain(int32_t fd) {
    return (int32_t)tcdrain((int)fd);
}

int32_t bp_tcflush(int32_t fd, int32_t queue) {
    return (int32_t)tcflush((int)fd, (int)queue);
}

int32_t bp_tcflow(int32_t fd, int32_t action) {
    return (int32_t)tcflow((int)fd, (int)action);
}

int32_t bp_tcsendbreak(int32_t fd, int32_t duration) {
    return (int32_t)tcsendbreak((int)fd, (int)duration);
}

int32_t bp_tcgetwinsize(int32_t fd, int32_t *out2, size_t cap) {
    struct winsize ws;
    memset(&ws, 0, sizeof(ws));
    if (ioctl((int)fd, TIOCGWINSZ, &ws) != 0) { return -1; }
    if (out2 != NULL && cap >= 2) {
        out2[0] = (int32_t)ws.ws_row;
        out2[1] = (int32_t)ws.ws_col;
    }
    return 0;
}

int32_t bp_tcsetwinsize(int32_t fd, int32_t rows, int32_t cols) {
    struct winsize ws;
    memset(&ws, 0, sizeof(ws));
    ws.ws_row = (unsigned short)rows;
    ws.ws_col = (unsigned short)cols;
    return (int32_t)ioctl((int)fd, TIOCSWINSZ, &ws);
}

struct bp_kv {
    const char *name;
    int64_t val;
};

static const struct bp_kv g_termios_consts[] = {
    {"TCSANOW", TCSANOW}, {"TCSADRAIN", TCSADRAIN}, {"TCSAFLUSH", TCSAFLUSH},
    {"TCIFLUSH", TCIFLUSH}, {"TCOFLUSH", TCOFLUSH}, {"TCIOFLUSH", TCIOFLUSH},
    {"TCOOFF", TCOOFF}, {"TCOON", TCOON}, {"TCIOFF", TCIOFF}, {"TCION", TCION},
    {"IGNBRK", IGNBRK}, {"BRKINT", BRKINT}, {"IGNPAR", IGNPAR},
    {"PARMRK", PARMRK}, {"INPCK", INPCK}, {"ISTRIP", ISTRIP},
    {"INLCR", INLCR}, {"IGNCR", IGNCR}, {"ICRNL", ICRNL},
#ifdef IUCLC
    {"IUCLC", IUCLC},
#endif
    {"IXON", IXON}, {"IXANY", IXANY}, {"IXOFF", IXOFF},
#ifdef IMAXBEL
    {"IMAXBEL", IMAXBEL},
#endif
#ifdef IUTF8
    {"IUTF8", IUTF8},
#endif
    {"OPOST", OPOST},
#ifdef OLCUC
    {"OLCUC", OLCUC},
#endif
    {"ONLCR", ONLCR}, {"OCRNL", OCRNL}, {"ONOCR", ONOCR}, {"ONLRET", ONLRET},
    {"OFILL", OFILL}, {"OFDEL", OFDEL}, {"NLDLY", NLDLY}, {"NL0", NL0},
    {"NL1", NL1}, {"CRDLY", CRDLY}, {"CR0", CR0}, {"CR1", CR1}, {"CR2", CR2},
    {"CR3", CR3}, {"TABDLY", TABDLY}, {"TAB0", TAB0}, {"TAB1", TAB1},
    {"TAB2", TAB2}, {"TAB3", TAB3}, {"BSDLY", BSDLY}, {"BS0", BS0},
    {"BS1", BS1}, {"VTDLY", VTDLY}, {"VT0", VT0}, {"VT1", VT1},
    {"FFDLY", FFDLY}, {"FF0", FF0}, {"FF1", FF1},
    {"CSIZE", CSIZE}, {"CS5", CS5}, {"CS6", CS6}, {"CS7", CS7}, {"CS8", CS8},
    {"CSTOPB", CSTOPB}, {"CREAD", CREAD}, {"PARENB", PARENB},
    {"PARODD", PARODD}, {"HUPCL", HUPCL}, {"CLOCAL", CLOCAL},
#ifdef CRTSCTS
    {"CRTSCTS", CRTSCTS},
#endif
    {"ISIG", ISIG}, {"ICANON", ICANON},
#ifdef XCASE
    {"XCASE", XCASE},
#endif
    {"ECHO", ECHO}, {"ECHOE", ECHOE}, {"ECHOK", ECHOK}, {"ECHONL", ECHONL},
    {"NOFLSH", NOFLSH}, {"TOSTOP", TOSTOP},
#ifdef ECHOCTL
    {"ECHOCTL", ECHOCTL},
#endif
#ifdef ECHOPRT
    {"ECHOPRT", ECHOPRT},
#endif
#ifdef ECHOKE
    {"ECHOKE", ECHOKE},
#endif
#ifdef FLUSHO
    {"FLUSHO", FLUSHO},
#endif
#ifdef PENDIN
    {"PENDIN", PENDIN},
#endif
    {"IEXTEN", IEXTEN},
    {"VINTR", VINTR}, {"VQUIT", VQUIT}, {"VERASE", VERASE}, {"VKILL", VKILL},
    {"VEOF", VEOF}, {"VTIME", VTIME}, {"VMIN", VMIN},
#ifdef VSWTC
    {"VSWTC", VSWTC},
#endif
    {"VSTART", VSTART}, {"VSTOP", VSTOP}, {"VSUSP", VSUSP}, {"VEOL", VEOL},
#ifdef VREPRINT
    {"VREPRINT", VREPRINT},
#endif
#ifdef VDISCARD
    {"VDISCARD", VDISCARD},
#endif
#ifdef VWERASE
    {"VWERASE", VWERASE},
#endif
#ifdef VLNEXT
    {"VLNEXT", VLNEXT},
#endif
#ifdef VEOL2
    {"VEOL2", VEOL2},
#endif
    {"NCCS", NCCS},
    {"B0", B0}, {"B50", B50}, {"B75", B75}, {"B110", B110}, {"B134", B134},
    {"B150", B150}, {"B200", B200}, {"B300", B300}, {"B600", B600},
    {"B1200", B1200}, {"B1800", B1800}, {"B2400", B2400}, {"B4800", B4800},
    {"B9600", B9600}, {"B19200", B19200}, {"B38400", B38400},
    {"B57600", B57600}, {"B115200", B115200}, {"B230400", B230400},
#ifdef B460800
    {"B460800", B460800},
#endif
#ifdef B500000
    {"B500000", B500000},
#endif
#ifdef B576000
    {"B576000", B576000},
#endif
#ifdef B921600
    {"B921600", B921600},
#endif
#ifdef B1000000
    {"B1000000", B1000000},
#endif
#ifdef B1152000
    {"B1152000", B1152000},
#endif
#ifdef B1500000
    {"B1500000", B1500000},
#endif
#ifdef B2000000
    {"B2000000", B2000000},
#endif
#ifdef B2500000
    {"B2500000", B2500000},
#endif
#ifdef B3000000
    {"B3000000", B3000000},
#endif
#ifdef B3500000
    {"B3500000", B3500000},
#endif
#ifdef B4000000
    {"B4000000", B4000000},
#endif
#ifdef CBAUD
    {"CBAUD", CBAUD},
#endif
#ifdef CBAUDEX
    {"CBAUDEX", CBAUDEX},
#endif
    {"TIOCGWINSZ", (int64_t)TIOCGWINSZ},
    {"TIOCSWINSZ", (int64_t)TIOCSWINSZ},
    {"TIOCGPGRP", (int64_t)TIOCGPGRP},
    {"TIOCSPGRP", (int64_t)TIOCSPGRP},
    {"TIOCOUTQ", (int64_t)TIOCOUTQ},
    {"TIOCSTI", (int64_t)TIOCSTI},
    {"TIOCMBIS", (int64_t)TIOCMBIS},
    {"TIOCMBIC", (int64_t)TIOCMBIC},
    {"TIOCMGET", (int64_t)TIOCMGET},
    {"TIOCMSET", (int64_t)TIOCMSET},
    {"TIOCNOTTY", (int64_t)TIOCNOTTY},
    {"TIOCSCTTY", (int64_t)TIOCSCTTY},
    {"FIONREAD", (int64_t)FIONREAD},
    {"FIONBIO", (int64_t)FIONBIO},
    {"FIOCLEX", (int64_t)FIOCLEX},
    {"FIONCLEX", (int64_t)FIONCLEX},
    {"TCGETS", (int64_t)TCGETS},
    {"TCSETS", (int64_t)TCSETS},
    {"TCSETSW", (int64_t)TCSETSW},
    {"TCSETSF", (int64_t)TCSETSF},
    {"TCSBRK", (int64_t)TCSBRK},
    {"TCXONC", (int64_t)TCXONC},
    {"TCFLSH", (int64_t)TCFLSH},
    {"TIOCEXCL", (int64_t)TIOCEXCL},
    {"TIOCNXCL", (int64_t)TIOCNXCL},
    {"TIOCINQ", (int64_t)TIOCINQ},
};

int32_t bp_termios_const_count(void) {
    return (int32_t)(sizeof(g_termios_consts) / sizeof(g_termios_consts[0]));
}

int32_t bp_termios_const_get(int32_t idx, uint8_t *name_buf, size_t ncap,
    int64_t *val_out, size_t vcap) {
    int32_t n = bp_termios_const_count();
    if (idx < 0 || idx >= n) { return -1; }
    const char *nm = g_termios_consts[idx].name;
    size_t len = strlen(nm);
    if (len > ncap) { len = ncap; }
    if (name_buf != NULL && len > 0) { memcpy(name_buf, nm, len); }
    if (val_out != NULL && vcap >= 1) { val_out[0] = g_termios_consts[idx].val; }
    return (int32_t)len;
}

/* ---- safe POSIX helpers: openpty, uname, umask, statvfs, getloadavg --- */

int32_t bp_openpty(int32_t *out2, size_t cap) {
    int master = posix_openpt(O_RDWR | O_NOCTTY | O_CLOEXEC);
    if (master < 0) { return -1; }
    if (grantpt(master) != 0 || unlockpt(master) != 0) {
        int saved = errno;
        close(master);
        errno = saved;
        return -1;
    }
    char name[256];
    if (ptsname_r(master, name, sizeof(name)) != 0) {
        int saved = errno;
        close(master);
        errno = saved;
        return -1;
    }
    int slave = open(name, O_RDWR | O_NOCTTY | O_CLOEXEC);
    if (slave < 0) {
        int saved = errno;
        close(master);
        errno = saved;
        return -1;
    }
    if (out2 != NULL && cap >= 2) {
        out2[0] = (int32_t)master;
        out2[1] = (int32_t)slave;
    }
    return 0;
}

uint32_t bp_umask(uint32_t mask) {
    return (uint32_t)umask((mode_t)mask);
}

int32_t bp_uname(uint8_t *out, size_t out_cap) {
    struct utsname u;
    if (uname(&u) != 0) { return -1; }
    size_t pos = 0;
    if (bp_pack_str(out, out_cap, &pos, u.sysname) != 0
        || bp_pack_str(out, out_cap, &pos, u.nodename) != 0
        || bp_pack_str(out, out_cap, &pos, u.release) != 0
        || bp_pack_str(out, out_cap, &pos, u.version) != 0
        || bp_pack_str(out, out_cap, &pos, u.machine) != 0) {
        errno = ERANGE;
        return -1;
    }
    return (int32_t)pos;
}

int32_t bp_statvfs_path(const uint8_t *path, size_t plen, int64_t *out11,
    size_t cap) {
    if (plen == 0 || plen >= 4096) {
        errno = (plen == 0) ? ENOENT : ENAMETOOLONG;
        return -1;
    }
    char buf[4096];
    memcpy(buf, path, plen);
    buf[plen] = '\0';
    struct statvfs st;
    if (statvfs(buf, &st) != 0) { return -1; }
    if (out11 != NULL && cap >= 11) {
        out11[0] = (int64_t)st.f_bsize;
        out11[1] = (int64_t)st.f_frsize;
        out11[2] = (int64_t)st.f_blocks;
        out11[3] = (int64_t)st.f_bfree;
        out11[4] = (int64_t)st.f_bavail;
        out11[5] = (int64_t)st.f_files;
        out11[6] = (int64_t)st.f_ffree;
        out11[7] = (int64_t)st.f_favail;
        out11[8] = (int64_t)st.f_flag;
        out11[9] = (int64_t)st.f_namemax;
        out11[10] = (int64_t)st.f_fsid;
    }
    return 0;
}

int32_t bp_statvfs_fd(int32_t fd, int64_t *out11, size_t cap) {
    struct statvfs st;
    if (fstatvfs((int)fd, &st) != 0) { return -1; }
    if (out11 != NULL && cap >= 11) {
        out11[0] = (int64_t)st.f_bsize;
        out11[1] = (int64_t)st.f_frsize;
        out11[2] = (int64_t)st.f_blocks;
        out11[3] = (int64_t)st.f_bfree;
        out11[4] = (int64_t)st.f_bavail;
        out11[5] = (int64_t)st.f_files;
        out11[6] = (int64_t)st.f_ffree;
        out11[7] = (int64_t)st.f_favail;
        out11[8] = (int64_t)st.f_flag;
        out11[9] = (int64_t)st.f_namemax;
        out11[10] = (int64_t)st.f_fsid;
    }
    return 0;
}

int32_t bp_getloadavg(double *out3, size_t cap) {
    if (out3 == NULL || cap < 3) { errno = EINVAL; return -1; }
    int n = getloadavg(out3, 3);
    if (n != 3) { errno = ENOSYS; return -1; }
    return 0;
}

int32_t bp_getgroups(uint32_t *out, size_t cap) {
    int n = getgroups(0, NULL);
    if (n <= 0) { return (int32_t)n; }
    if (out == NULL || cap < (size_t)n) { return (int32_t)n; }
    gid_t *tmp = (gid_t *)malloc((size_t)n * sizeof(gid_t));
    if (!tmp) { errno = ENOMEM; return -1; }
    int r = getgroups(n, tmp);
    if (r < 0) { free(tmp); return -1; }
    for (int i = 0; i < r; i++) { out[i] = (uint32_t)tmp[i]; }
    free(tmp);
    return (int32_t)r;
}

int32_t bp_ttyname(int32_t fd, uint8_t *out, size_t cap) {
    char buf[256];
    int rc = ttyname_r((int)fd, buf, sizeof(buf));
    if (rc != 0) { errno = rc; return -1; }
    size_t len = strlen(buf);
    if (len > cap) { errno = ERANGE; return -1; }
    if (out != NULL && len > 0) { memcpy(out, buf, len); }
    return (int32_t)len;
}

int32_t bp_times(double *out5, size_t cap) {
    if (out5 == NULL || cap < 5) { errno = EINVAL; return -1; }
    long hz = sysconf(_SC_CLK_TCK);
    if (hz <= 0) { hz = 100; }
    struct tms t;
    clock_t elapsed = times(&t);
    if (elapsed == (clock_t)-1) { return -1; }
    double dhz = (double)hz;
    out5[0] = (double)t.tms_utime / dhz;
    out5[1] = (double)t.tms_stime / dhz;
    out5[2] = (double)t.tms_cutime / dhz;
    out5[3] = (double)t.tms_cstime / dhz;
    out5[4] = (double)(uint64_t)elapsed / dhz;
    return 0;
}

static const struct bp_kv g_posix_consts[] = {
#ifdef O_DIRECT
    {"O_DIRECT", O_DIRECT},
#endif
#ifdef O_NOATIME
    {"O_NOATIME", O_NOATIME},
#endif
#ifdef O_PATH
    {"O_PATH", O_PATH},
#endif
#ifdef O_TMPFILE
    {"O_TMPFILE", O_TMPFILE},
#endif
#ifdef O_SYNC
    {"O_SYNC", O_SYNC},
#endif
#ifdef O_DSYNC
    {"O_DSYNC", O_DSYNC},
#endif
#ifdef O_ASYNC
    {"O_ASYNC", O_ASYNC},
#endif
#ifdef O_LARGEFILE
    {"O_LARGEFILE", O_LARGEFILE},
#endif
    {"EX_USAGE", EX_USAGE}, {"EX_DATAERR", EX_DATAERR},
    {"EX_NOINPUT", EX_NOINPUT}, {"EX_NOUSER", EX_NOUSER},
    {"EX_NOHOST", EX_NOHOST}, {"EX_UNAVAILABLE", EX_UNAVAILABLE},
    {"EX_SOFTWARE", EX_SOFTWARE}, {"EX_OSERR", EX_OSERR},
    {"EX_OSFILE", EX_OSFILE}, {"EX_CANTCREAT", EX_CANTCREAT},
    {"EX_IOERR", EX_IOERR}, {"EX_TEMPFAIL", EX_TEMPFAIL},
    {"EX_PROTOCOL", EX_PROTOCOL}, {"EX_NOPERM", EX_NOPERM},
    {"EX_CONFIG", EX_CONFIG},
    {"ST_RDONLY", ST_RDONLY}, {"ST_NOSUID", ST_NOSUID},
    {"ST_NODEV", ST_NODEV}, {"ST_NOEXEC", ST_NOEXEC},
    {"ST_SYNCHRONOUS", ST_SYNCHRONOUS}, {"ST_MANDLOCK", ST_MANDLOCK},
    {"ST_WRITE", ST_WRITE}, {"ST_APPEND", ST_APPEND},
    {"ST_NOATIME", ST_NOATIME},
    {"ST_NODIRATIME", ST_NODIRATIME},
#ifdef ST_RELATIME
    {"ST_RELATIME", ST_RELATIME},
#endif
    {"SCHED_OTHER", SCHED_OTHER}, {"SCHED_FIFO", SCHED_FIFO},
    {"SCHED_RR", SCHED_RR},
#ifdef SCHED_BATCH
    {"SCHED_BATCH", SCHED_BATCH},
#endif
#ifdef SCHED_IDLE
    {"SCHED_IDLE", SCHED_IDLE},
#endif
#ifdef SCHED_RESET_ON_FORK
    {"SCHED_RESET_ON_FORK", SCHED_RESET_ON_FORK},
#endif
#ifdef SEEK_DATA
    {"SEEK_DATA", SEEK_DATA},
#endif
#ifdef SEEK_HOLE
    {"SEEK_HOLE", SEEK_HOLE},
#endif
#ifdef GRND_RANDOM
    {"GRND_RANDOM", GRND_RANDOM},
#endif
#ifdef GRND_NONBLOCK
    {"GRND_NONBLOCK", GRND_NONBLOCK},
#endif
    {"RTLD_LAZY", RTLD_LAZY}, {"RTLD_NOW", RTLD_NOW},
    {"RTLD_GLOBAL", RTLD_GLOBAL}, {"RTLD_LOCAL", RTLD_LOCAL},
    {"RTLD_NODELETE", RTLD_NODELETE}, {"RTLD_NOLOAD", RTLD_NOLOAD},
#ifdef RTLD_DEEPBIND
    {"RTLD_DEEPBIND", RTLD_DEEPBIND},
#endif
    {"POSIX_FADV_NORMAL", POSIX_FADV_NORMAL},
    {"POSIX_FADV_RANDOM", POSIX_FADV_RANDOM},
    {"POSIX_FADV_SEQUENTIAL", POSIX_FADV_SEQUENTIAL},
    {"POSIX_FADV_WILLNEED", POSIX_FADV_WILLNEED},
    {"POSIX_FADV_DONTNEED", POSIX_FADV_DONTNEED},
    {"POSIX_FADV_NOREUSE", POSIX_FADV_NOREUSE},
#ifdef RWF_DSYNC
    {"RWF_DSYNC", RWF_DSYNC},
#endif
#ifdef RWF_HIPRI
    {"RWF_HIPRI", RWF_HIPRI},
#endif
#ifdef RWF_SYNC
    {"RWF_SYNC", RWF_SYNC},
#endif
#ifdef RWF_NOWAIT
    {"RWF_NOWAIT", RWF_NOWAIT},
#endif
#ifdef RWF_APPEND
    {"RWF_APPEND", RWF_APPEND},
#endif
    {"P_ALL", P_ALL}, {"P_PID", P_PID}, {"P_PGID", P_PGID},
    {"P_PIDFD", 3},
    {"WEXITED", WEXITED}, {"WSTOPPED", WSTOPPED}, {"WNOWAIT", WNOWAIT},
    {"CLD_EXITED", CLD_EXITED}, {"CLD_KILLED", CLD_KILLED},
    {"CLD_DUMPED", CLD_DUMPED}, {"CLD_TRAPPED", CLD_TRAPPED},
    {"CLD_STOPPED", CLD_STOPPED}, {"CLD_CONTINUED", CLD_CONTINUED},
    {"NGROUPS_MAX", NGROUPS_MAX}, {"TMP_MAX", TMP_MAX},
    {"O_ACCMODE", O_ACCMODE},
#ifdef O_FSYNC
    {"O_FSYNC", O_FSYNC},
#endif
    {"O_SYNC", O_SYNC}, {"O_DSYNC", O_DSYNC},
#ifdef O_RSYNC
    {"O_RSYNC", O_RSYNC},
#endif
#ifdef O_DIRECT
    {"O_DIRECT", O_DIRECT},
#endif
#ifdef O_NOATIME
    {"O_NOATIME", O_NOATIME},
#endif
#ifdef O_PATH
    {"O_PATH", O_PATH},
#endif
#ifdef O_TMPFILE
    {"O_TMPFILE", O_TMPFILE},
#endif
    {"O_NDELAY", O_NDELAY}, {"O_NOCTTY", O_NOCTTY},
    {"O_NOFOLLOW", O_NOFOLLOW}, {"O_DIRECTORY", O_DIRECTORY},
    {"O_CLOEXEC", O_CLOEXEC},
#ifdef O_LARGEFILE
    {"O_LARGEFILE", O_LARGEFILE},
#endif
#ifdef CLONE_NEWNS
    {"CLONE_NEWNS", CLONE_NEWNS},
#endif
#ifdef CLONE_NEWCGROUP
    {"CLONE_NEWCGROUP", CLONE_NEWCGROUP},
#endif
#ifdef CLONE_NEWUTS
    {"CLONE_NEWUTS", CLONE_NEWUTS},
#endif
#ifdef CLONE_NEWIPC
    {"CLONE_NEWIPC", CLONE_NEWIPC},
#endif
#ifdef CLONE_NEWUSER
    {"CLONE_NEWUSER", CLONE_NEWUSER},
#endif
#ifdef CLONE_NEWPID
    {"CLONE_NEWPID", CLONE_NEWPID},
#endif
#ifdef CLONE_NEWNET
    {"CLONE_NEWNET", CLONE_NEWNET},
#endif
#ifdef CLONE_NEWTIME
    {"CLONE_NEWTIME", CLONE_NEWTIME},
#endif
#ifdef CLONE_FS
    {"CLONE_FS", CLONE_FS},
#endif
#ifdef CLONE_FILES
    {"CLONE_FILES", CLONE_FILES},
#endif
#ifdef CLONE_SIGHAND
    {"CLONE_SIGHAND", CLONE_SIGHAND},
#endif
#ifdef CLONE_THREAD
    {"CLONE_THREAD", CLONE_THREAD},
#endif
#ifdef CLONE_SYSVSEM
    {"CLONE_SYSVSEM", CLONE_SYSVSEM},
#endif
#ifdef EFD_CLOEXEC
    {"EFD_CLOEXEC", EFD_CLOEXEC},
#endif
#ifdef EFD_NONBLOCK
    {"EFD_NONBLOCK", EFD_NONBLOCK},
#endif
#ifdef EFD_SEMAPHORE
    {"EFD_SEMAPHORE", EFD_SEMAPHORE},
#endif
#ifdef MFD_CLOEXEC
    {"MFD_CLOEXEC", MFD_CLOEXEC},
#endif
#ifdef MFD_ALLOW_SEALING
    {"MFD_ALLOW_SEALING", MFD_ALLOW_SEALING},
#endif
#ifdef MFD_HUGETLB
    {"MFD_HUGETLB", MFD_HUGETLB},
#endif
#ifdef MFD_HUGE_SHIFT
    {"MFD_HUGE_SHIFT", MFD_HUGE_SHIFT},
#endif
#ifdef MFD_HUGE_MASK
    {"MFD_HUGE_MASK", MFD_HUGE_MASK},
#endif
#ifdef MFD_HUGE_64KB
    {"MFD_HUGE_64KB", (int64_t)MFD_HUGE_64KB},
#endif
#ifdef MFD_HUGE_512KB
    {"MFD_HUGE_512KB", (int64_t)MFD_HUGE_512KB},
#endif
#ifdef MFD_HUGE_1MB
    {"MFD_HUGE_1MB", (int64_t)MFD_HUGE_1MB},
#endif
#ifdef MFD_HUGE_2MB
    {"MFD_HUGE_2MB", (int64_t)MFD_HUGE_2MB},
#endif
#ifdef MFD_HUGE_8MB
    {"MFD_HUGE_8MB", (int64_t)MFD_HUGE_8MB},
#endif
#ifdef MFD_HUGE_16MB
    {"MFD_HUGE_16MB", (int64_t)MFD_HUGE_16MB},
#endif
#ifdef MFD_HUGE_32MB
    {"MFD_HUGE_32MB", (int64_t)MFD_HUGE_32MB},
#endif
#ifdef MFD_HUGE_256MB
    {"MFD_HUGE_256MB", (int64_t)MFD_HUGE_256MB},
#endif
#ifdef MFD_HUGE_512MB
    {"MFD_HUGE_512MB", (int64_t)MFD_HUGE_512MB},
#endif
#ifdef MFD_HUGE_1GB
    {"MFD_HUGE_1GB", (int64_t)MFD_HUGE_1GB},
#endif
#ifdef MFD_HUGE_2GB
    {"MFD_HUGE_2GB", (int64_t)MFD_HUGE_2GB},
#endif
#ifdef MFD_HUGE_16GB
    {"MFD_HUGE_16GB", (int64_t)MFD_HUGE_16GB},
#endif
    {"PIDFD_NONBLOCK", O_NONBLOCK},
    {"F_LOCK", F_LOCK}, {"F_TLOCK", F_TLOCK},
    {"F_ULOCK", F_ULOCK}, {"F_TEST", F_TEST},
    {"POSIX_SPAWN_OPEN", 0}, {"POSIX_SPAWN_CLOSE", 1}, {"POSIX_SPAWN_DUP2", 2},
#ifdef SPLICE_F_MOVE
    {"SPLICE_F_MOVE", SPLICE_F_MOVE},
#endif
#ifdef SPLICE_F_NONBLOCK
    {"SPLICE_F_NONBLOCK", SPLICE_F_NONBLOCK},
#endif
#ifdef SPLICE_F_MORE
    {"SPLICE_F_MORE", SPLICE_F_MORE},
#endif
#ifdef XATTR_CREATE
    {"XATTR_CREATE", XATTR_CREATE},
#endif
#ifdef XATTR_REPLACE
    {"XATTR_REPLACE", XATTR_REPLACE},
#endif
    {"XATTR_SIZE_MAX", 65536},
    /* P_WAIT / P_NOWAIT / P_NOWAITO are defined by os.py on POSIX (not posix). */
};

int32_t bp_utimensat(int32_t dirfd, const uint8_t *path, size_t plen,
    int32_t has_times, int64_t a_sec, int64_t a_nsec,
    int64_t m_sec, int64_t m_nsec, int32_t follow) {
    char *pb = (char *)malloc(plen + 1);
    if (!pb) { errno = ENOMEM; return -1; }
    if (plen > 0 && path != NULL) { memcpy(pb, path, plen); }
    pb[plen] = '\0';
    struct timespec ts[2];
    const struct timespec *tsp = NULL;
    if (has_times) {
        ts[0].tv_sec = (time_t)a_sec;
        ts[0].tv_nsec = (long)a_nsec;
        ts[1].tv_sec = (time_t)m_sec;
        ts[1].tv_nsec = (long)m_nsec;
        tsp = ts;
    }
    int dfd = (dirfd == -100) ? AT_FDCWD : dirfd;
    int flags = follow ? 0 : AT_SYMLINK_NOFOLLOW;
    int rc = utimensat(dfd, pb, tsp, flags);
    free(pb);
    return (rc == 0) ? 0 : -1;
}

int32_t bp_futimens(int32_t fd, int32_t has_times, int64_t a_sec,
    int64_t a_nsec, int64_t m_sec, int64_t m_nsec) {
    struct timespec ts[2];
    const struct timespec *tsp = NULL;
    if (has_times) {
        ts[0].tv_sec = (time_t)a_sec;
        ts[0].tv_nsec = (long)a_nsec;
        ts[1].tv_sec = (time_t)m_sec;
        ts[1].tv_nsec = (long)m_nsec;
        tsp = ts;
    }
    return (futimens(fd, tsp) == 0) ? 0 : -1;
}

int32_t bp_chown(int32_t dirfd, const uint8_t *path, size_t plen,
    int64_t uid, int64_t gid, int32_t follow) {
    if (uid < -1 || uid > 0xFFFFFFFFLL || gid < -1 || gid > 0xFFFFFFFFLL) {
        errno = EINVAL;
        return -1;
    }
    char *pb = (char *)malloc(plen + 1);
    if (!pb) { errno = ENOMEM; return -1; }
    if (plen > 0 && path != NULL) { memcpy(pb, path, plen); }
    pb[plen] = '\0';
    int dfd = (dirfd == -100) ? AT_FDCWD : dirfd;
    int flags = follow ? 0 : AT_SYMLINK_NOFOLLOW;
    int rc = fchownat(dfd, pb, (uid_t)uid, (gid_t)gid, flags);
    free(pb);
    return (rc == 0) ? 0 : -1;
}

int32_t bp_isatty(int32_t fd) {
    return isatty(fd) ? 1 : 0;
}

int32_t bp_clock_gettime(int32_t clk_id, int64_t *out2, size_t cap) {
    struct timespec ts;
    if (clock_gettime((clockid_t)clk_id, &ts) != 0) { return -1; }
    if (out2 != NULL && cap >= 2) {
        out2[0] = (int64_t)ts.tv_sec;
        out2[1] = (int64_t)ts.tv_nsec;
    }
    return 0;
}

int32_t bp_clock_getres(int32_t clk_id, int64_t *out2, size_t cap) {
    struct timespec ts;
    if (clock_getres((clockid_t)clk_id, &ts) != 0) { return -1; }
    if (out2 != NULL && cap >= 2) {
        out2[0] = (int64_t)ts.tv_sec;
        out2[1] = (int64_t)ts.tv_nsec;
    }
    return 0;
}

int32_t bp_clock_settime(int32_t clk_id, int64_t sec, int64_t nsec) {
    struct timespec ts;
    ts.tv_sec = (time_t)sec;
    ts.tv_nsec = (long)nsec;
    return (clock_settime((clockid_t)clk_id, &ts) == 0) ? 0 : -1;
}

int32_t bp_sock_info(int32_t fd, int32_t *out3, size_t cap) {
    int dom = -1, st = -1, pr = 0;
    socklen_t len = sizeof(int);
    if (getsockopt(fd, SOL_SOCKET, SO_DOMAIN, &dom, &len) != 0) { return -1; }
    len = sizeof(int);
    if (getsockopt(fd, SOL_SOCKET, SO_TYPE, &st, &len) != 0) { return -1; }
    len = sizeof(int);
    if (getsockopt(fd, SOL_SOCKET, SO_PROTOCOL, &pr, &len) != 0) { pr = 0; }
    if (out3 != NULL && cap >= 3) {
        out3[0] = dom;
        out3[1] = st;
        out3[2] = pr;
    }
    return 0;
}

int32_t bp_unix_socket(int32_t stype) {
    int fd = socket(AF_UNIX, stype | SOCK_CLOEXEC, 0);
    return (fd >= 0) ? fd : -1;
}

int32_t bp_unix_bind(int32_t fd, const uint8_t *addr, size_t alen) {
    struct sockaddr_un su;
    memset(&su, 0, sizeof(su));
    su.sun_family = AF_UNIX;
    socklen_t slen;
    if (alen == 0) {
        /* Linux autobind */
        slen = (socklen_t)offsetof(struct sockaddr_un, sun_path);
    } else if (addr[0] == 0) {
        /* Abstract namespace: no trailing NUL terminator */
        if (alen > sizeof(su.sun_path)) { errno = EINVAL; return -1; }
        memcpy(su.sun_path, addr, alen);
        slen = (socklen_t)(offsetof(struct sockaddr_un, sun_path) + alen);
    } else {
        if (alen >= sizeof(su.sun_path)) { errno = EINVAL; return -1; }
        memcpy(su.sun_path, addr, alen);
        su.sun_path[alen] = '\0';
        slen = (socklen_t)(offsetof(struct sockaddr_un, sun_path) + alen + 1);
    }
    return (bind(fd, (struct sockaddr *)&su, slen) == 0) ? 0 : -1;
}

int32_t bp_sethostname(const uint8_t *name, size_t len) {
    return sethostname((const char *)name, len);
}

int32_t bp_unix_connect(int32_t fd, const uint8_t *addr, size_t alen) {
    struct sockaddr_un su;
    memset(&su, 0, sizeof(su));
    su.sun_family = AF_UNIX;
    socklen_t slen;
    if (alen > 0 && addr[0] == 0) {
        if (alen > sizeof(su.sun_path)) { errno = EINVAL; return -1; }
        memcpy(su.sun_path, addr, alen);
        slen = (socklen_t)(offsetof(struct sockaddr_un, sun_path) + alen);
    } else {
        if (alen >= sizeof(su.sun_path)) { errno = EINVAL; return -1; }
        if (alen > 0) { memcpy(su.sun_path, addr, alen); }
        su.sun_path[alen] = '\0';
        slen = (socklen_t)(offsetof(struct sockaddr_un, sun_path) + alen + 1);
    }
    return (connect(fd, (struct sockaddr *)&su, slen) == 0) ? 0 : -1;
}

int32_t bp_unix_listen(int32_t fd, int32_t backlog) {
    return (listen(fd, backlog) == 0) ? 0 : -1;
}

int32_t bp_unix_getsockname(int32_t fd, uint8_t *out, size_t cap) {
    struct sockaddr_un su;
    memset(&su, 0, sizeof(su));
    socklen_t slen = sizeof(su);
    if (getsockname(fd, (struct sockaddr *)&su, &slen) != 0) { return -1; }
    if (slen > (socklen_t)sizeof(su)) { slen = (socklen_t)sizeof(su); }
    size_t hdr = offsetof(struct sockaddr_un, sun_path);
    if (slen <= hdr) { return 0; }
    size_t plen = (size_t)slen - hdr;
    if (su.sun_path[0] == '\0') {
        /* Abstract socket: exact length */
        if (plen > cap) { plen = cap; }
        if (out != NULL && plen > 0) { memcpy(out, su.sun_path, plen); }
        return (int32_t)plen;
    }
    /* Pathname socket: strip trailing NUL(s) */
    size_t n = strnlen(su.sun_path, plen);
    if (n > cap) { n = cap; }
    if (out != NULL && n > 0) { memcpy(out, su.sun_path, n); }
    return (int32_t)n;
}

static void bp_fill_stat13(const struct stat *st, int64_t *out13, size_t cap) {
    if (out13 == NULL || cap < 13) { return; }
    out13[0] = (int64_t)st->st_mode;
    out13[1] = (int64_t)st->st_ino;
    out13[2] = (int64_t)st->st_dev;
    out13[3] = (int64_t)st->st_nlink;
    out13[4] = (int64_t)st->st_uid;
    out13[5] = (int64_t)st->st_gid;
    out13[6] = (int64_t)st->st_size;
    out13[7] = (int64_t)st->st_atim.tv_sec;
    out13[8] = (int64_t)st->st_atim.tv_nsec;
    out13[9] = (int64_t)st->st_mtim.tv_sec;
    out13[10] = (int64_t)st->st_mtim.tv_nsec;
    out13[11] = (int64_t)st->st_ctim.tv_sec;
    out13[12] = (int64_t)st->st_ctim.tv_nsec;
    if (cap >= 16) {
        out13[13] = (int64_t)st->st_blksize;
        out13[14] = (int64_t)st->st_blocks;
        out13[15] = (int64_t)st->st_rdev;
    }
}

int32_t bp_stat_at(int32_t dirfd, const uint8_t *path, size_t plen,
    int32_t follow, int64_t *out13, size_t cap) {
    char *pb = (char *)malloc(plen + 1);
    if (!pb) { errno = ENOMEM; return -1; }
    if (plen > 0 && path != NULL) { memcpy(pb, path, plen); }
    pb[plen] = '\0';
    int dfd = (dirfd == -100) ? AT_FDCWD : dirfd;
    int flags = follow ? 0 : AT_SYMLINK_NOFOLLOW;
    struct stat st;
    int rc = fstatat(dfd, pb, &st, flags);
    free(pb);
    if (rc != 0) { return -1; }
    bp_fill_stat13(&st, out13, cap);
    return 0;
}

int32_t bp_fstat(int32_t fd, int64_t *out13, size_t cap) {
    struct stat st;
    if (fstat(fd, &st) != 0) { return -1; }
    bp_fill_stat13(&st, out13, cap);
    return 0;
}

int32_t bp_tzset_info(int64_t *out3, size_t ocap, uint8_t *names_buf,
    size_t ncap) {
    bp_env_lock();
    tzset();
    int64_t tz_off = (int64_t)timezone;
    int64_t alt_off = tz_off;
    int64_t dl = 0;
    const char *n0 = (tzname[0] != NULL) ? tzname[0] : "";
    const char *n1 = (tzname[1] != NULL) ? tzname[1] : n0;
    /* Probe Jan 1 and Jul 1 of the current year (matching CPython timemodule.c)
     * so 30-min DST, negative DST, and non-DST zones compute exact altzone. */
    time_t now = time(NULL);
    struct tm cur;
    if (localtime_r(&now, &cur) != NULL) {
        struct tm jan = {0};
        jan.tm_year = cur.tm_year;
        jan.tm_mon = 0;
        jan.tm_mday = 1;
        jan.tm_isdst = -1;
        time_t t_jan = mktime(&jan);
        struct tm jul = {0};
        jul.tm_year = cur.tm_year;
        jul.tm_mon = 6;
        jul.tm_mday = 1;
        jul.tm_isdst = -1;
        time_t t_jul = mktime(&jul);
        struct tm r_jan, r_jul;
        if (t_jan != (time_t)-1 && t_jul != (time_t)-1
            && localtime_r(&t_jan, &r_jan) != NULL
            && localtime_r(&t_jul, &r_jul) != NULL) {
            if (r_jan.tm_isdst <= 0 && r_jul.tm_isdst > 0) {
                tz_off = -(int64_t)r_jan.tm_gmtoff;
                alt_off = -(int64_t)r_jul.tm_gmtoff;
                dl = 1;
                if (r_jan.tm_zone) { n0 = r_jan.tm_zone; }
                if (r_jul.tm_zone) { n1 = r_jul.tm_zone; }
            } else if (r_jul.tm_isdst <= 0 && r_jan.tm_isdst > 0) {
                tz_off = -(int64_t)r_jul.tm_gmtoff;
                alt_off = -(int64_t)r_jan.tm_gmtoff;
                dl = 1;
                if (r_jul.tm_zone) { n0 = r_jul.tm_zone; }
                if (r_jan.tm_zone) { n1 = r_jan.tm_zone; }
            } else {
                tz_off = -(int64_t)r_jan.tm_gmtoff;
                alt_off = tz_off;
                dl = 0;
                if (r_jan.tm_zone) { n0 = r_jan.tm_zone; }
                n1 = n0;
            }
        }
    }
    if (out3 != NULL && ocap >= 3) {
        out3[0] = tz_off;
        out3[1] = alt_off;
        out3[2] = dl;
    }
    size_t pos = 0;
    int pack_err = 0;
    if (names_buf != NULL && ncap > 0) {
        if (bp_pack_str(names_buf, ncap, &pos, n0) != 0
            || bp_pack_str(names_buf, ncap, &pos, n1) != 0) {
            pack_err = 1;
        }
    }
    bp_env_unlock();
    return pack_err ? -1 : (int32_t)pos;
}

int32_t bp_localtime_off(int64_t secs, int64_t *out2, size_t ocap,
    uint8_t *zbuf, size_t zcap) {
    time_t t = (time_t)secs;
    struct tm tm;
    bp_env_lock();
    struct tm *res = localtime_r(&t, &tm);
    if (res == NULL) {
        bp_env_unlock();
        errno = EOVERFLOW;
        return -1;
    }
    if (out2 != NULL && ocap >= 2) {
        out2[0] = (int64_t)tm.tm_gmtoff;
        out2[1] = (int64_t)tm.tm_isdst;
    }
    const char *zn = (tm.tm_zone != NULL) ? tm.tm_zone : "";
    size_t len = strlen(zn);
    if (len > zcap) { len = zcap; }
    if (zbuf != NULL && len > 0) { memcpy(zbuf, zn, len); }
    bp_env_unlock();
    return (int32_t)len;
}

int32_t bp_posix_const_count(void) {
    return (int32_t)(sizeof(g_posix_consts) / sizeof(g_posix_consts[0]));
}

int32_t bp_posix_const_get(int32_t idx, uint8_t *name_buf, size_t ncap,
    int64_t *val_out, size_t vcap) {
    int32_t n = bp_posix_const_count();
    if (idx < 0 || idx >= n) { return -1; }
    const char *nm = g_posix_consts[idx].name;
    size_t len = strlen(nm);
    if (len > ncap) { len = ncap; }
    if (name_buf != NULL && len > 0) { memcpy(name_buf, nm, len); }
    if (val_out != NULL && vcap >= 1) { val_out[0] = g_posix_consts[idx].val; }
    return (int32_t)len;
}

int32_t bp_char_is_signed(void) {
    return (CHAR_MIN < 0) ? 1 : 0;
}

int32_t bp_fchmodat(int32_t dirfd, const uint8_t *path, size_t plen,
    uint32_t mode, int32_t follow) {
    if (plen == 0) { errno = ENOENT; return -1; }
    for (size_t i = 0; i < plen; i++) {
        if (path[i] == 0) { errno = EINVAL; return -1; }
    }
    char stack_buf[4096];
    char *cpath = stack_buf;
    if (plen >= sizeof(stack_buf)) {
        cpath = (char *)malloc(plen + 1);
        if (cpath == NULL) { errno = ENOMEM; return -1; }
    }
    memcpy(cpath, path, plen);
    cpath[plen] = '\0';
    int dfd = (dirfd == -100) ? AT_FDCWD : (int)dirfd;
    int flags = follow ? 0 : AT_SYMLINK_NOFOLLOW;
    int rc;
    do {
        rc = fchmodat(dfd, cpath, (mode_t)mode, flags);
    } while (rc < 0 && errno == EINTR);
    int saved = errno;
    if (cpath != stack_buf) { free(cpath); }
    errno = saved;
    return (rc < 0) ? -1 : 0;
}

int32_t bp_fchmod(int32_t fd, uint32_t mode) {
    int rc;
    do {
        rc = fchmod((int)fd, (mode_t)mode);
    } while (rc < 0 && errno == EINTR);
    return (rc < 0) ? -1 : 0;
}

int32_t bp_listdir(const uint8_t *path, size_t plen, int32_t fd,
    uint8_t *out, size_t ocap, uint64_t *need_out, size_t ncap) {
    DIR *d = NULL;
    if (fd >= 0) {
        int dfd = fcntl((int)fd, F_DUPFD_CLOEXEC, 0);
        if (dfd < 0) { return -1; }
        d = fdopendir(dfd);
        if (d == NULL) {
            int saved = errno;
            close(dfd);
            errno = saved;
            return -1;
        }
        rewinddir(d);
    } else {
        if (plen == 0) { errno = ENOENT; return -1; }
        for (size_t i = 0; i < plen; i++) {
            if (path[i] == 0) { errno = EINVAL; return -1; }
        }
        char stack_buf[4096];
        char *cpath = stack_buf;
        if (plen >= sizeof(stack_buf)) {
            cpath = (char *)malloc(plen + 1);
            if (cpath == NULL) { errno = ENOMEM; return -1; }
        }
        memcpy(cpath, path, plen);
        cpath[plen] = '\0';
        d = opendir(cpath);
        int saved = errno;
        if (cpath != stack_buf) { free(cpath); }
        if (d == NULL) {
            errno = saved;
            return -1;
        }
    }
    size_t total = 0;
    size_t pos = 0;
    for (;;) {
        errno = 0;
        struct dirent *ent = readdir(d);
        if (ent == NULL) {
            if (errno != 0) {
                int saved = errno;
                closedir(d);
                errno = saved;
                return -1;
            }
            break;
        }
        const char *nm = ent->d_name;
        if (nm[0] == '.' && (nm[1] == '\0'
            || (nm[1] == '.' && nm[2] == '\0'))) {
            continue;
        }
        size_t len = strlen(nm);
        if (out != NULL && pos + len + 1 <= ocap) {
            memcpy(out + pos, nm, len);
            out[pos + len] = '\0';
            pos += len + 1;
        }
        total += len + 1;
    }
    closedir(d);
    if (need_out != NULL && ncap >= 1) {
        need_out[0] = (uint64_t)total;
    }
    return 0;
}

int32_t bp_getcwd(uint8_t *out, size_t ocap) {
    if (out == NULL || ocap == 0) { errno = EINVAL; return -1; }
    if (getcwd((char *)out, ocap) == NULL) { return -1; }
    return (int32_t)strlen((char *)out);
}

/* ---- _locale ---------------------------------------------------------- */

int32_t bp_locale_consts(int32_t *out, size_t cap) {
    if (out == NULL || cap < 8) { return -1; }
    out[0] = (int32_t)LC_CTYPE;
    out[1] = (int32_t)LC_NUMERIC;
    out[2] = (int32_t)LC_TIME;
    out[3] = (int32_t)LC_COLLATE;
    out[4] = (int32_t)LC_MONETARY;
    out[5] = (int32_t)LC_MESSAGES;
    out[6] = (int32_t)LC_ALL;
    out[7] = (int32_t)CHAR_MAX;
    return 8;
}

static const struct { const char *name; nl_item item; } g_langinfo[] = {
    {"DAY_1", DAY_1}, {"DAY_2", DAY_2}, {"DAY_3", DAY_3}, {"DAY_4", DAY_4},
    {"DAY_5", DAY_5}, {"DAY_6", DAY_6}, {"DAY_7", DAY_7}, {"ABDAY_1", ABDAY_1},
    {"ABDAY_2", ABDAY_2}, {"ABDAY_3", ABDAY_3}, {"ABDAY_4", ABDAY_4},
    {"ABDAY_5", ABDAY_5}, {"ABDAY_6", ABDAY_6}, {"ABDAY_7", ABDAY_7},
    {"MON_1", MON_1}, {"MON_2", MON_2}, {"MON_3", MON_3}, {"MON_4", MON_4},
    {"MON_5", MON_5}, {"MON_6", MON_6}, {"MON_7", MON_7}, {"MON_8", MON_8},
    {"MON_9", MON_9}, {"MON_10", MON_10}, {"MON_11", MON_11},
    {"MON_12", MON_12}, {"ABMON_1", ABMON_1}, {"ABMON_2", ABMON_2},
    {"ABMON_3", ABMON_3}, {"ABMON_4", ABMON_4}, {"ABMON_5", ABMON_5},
    {"ABMON_6", ABMON_6}, {"ABMON_7", ABMON_7}, {"ABMON_8", ABMON_8},
    {"ABMON_9", ABMON_9}, {"ABMON_10", ABMON_10}, {"ABMON_11", ABMON_11},
    {"ABMON_12", ABMON_12}, {"RADIXCHAR", RADIXCHAR}, {"THOUSEP", THOUSEP},
    {"CRNCYSTR", CRNCYSTR}, {"D_T_FMT", D_T_FMT}, {"D_FMT", D_FMT},
    {"T_FMT", T_FMT}, {"AM_STR", AM_STR}, {"PM_STR", PM_STR},
    {"CODESET", CODESET}, {"T_FMT_AMPM", T_FMT_AMPM}, {"ERA", ERA},
    {"ERA_D_FMT", ERA_D_FMT}, {"ERA_D_T_FMT", ERA_D_T_FMT},
    {"ERA_T_FMT", ERA_T_FMT}, {"ALT_DIGITS", ALT_DIGITS}, {"YESEXPR", YESEXPR},
    {"NOEXPR", NOEXPR}, {"_DATE_FMT", _DATE_FMT},
};

/* Copies `s` without its NUL if it fits. Returns its length either way, so
 * a caller with too little room can try again. */
static int32_t bp_copy_text(const char *s, uint8_t *out, size_t cap) {
    size_t len = strlen(s);
    if (len <= cap) { memcpy(out, s, len); }
    return (int32_t)len;
}

/* The name and value of the langinfo constant at `index`. Returns the
 * length of the name, or -1 past the last one. */
int32_t bp_langinfo_constant(uint32_t index, uint8_t *name, size_t cap,
    int32_t *item) {
    if (index >= sizeof(g_langinfo) / sizeof(g_langinfo[0])) { return -1; }
    *item = (int32_t)g_langinfo[index].item;
    return bp_copy_text(g_langinfo[index].name, name, cap);
}

/* Joins the NUL-separated strings that glibc returns for `item` with
 * semicolons, as POSIX specifies the result. */
static int32_t bp_join_langinfo(const char *s, size_t max_count, uint8_t *out,
    size_t cap) {
    size_t len = 0;
    for (size_t count = 0; count < max_count && s[len] != '\0'; count++) {
        len += strlen(s + len) + 1;
    }
    len -= 1;
    if (len <= cap) {
        for (size_t i = 0; i < len; i++) {
            out[i] = s[i] != '\0' ? (uint8_t)s[i] : (uint8_t)';';
        }
    }
    return (int32_t)len;
}

/* Returns the length of the value of `item`, written to `out` if it fits,
 * or -1 for an item that is no known constant: glibc returns numbers in
 * the pointer for some of those. */
int32_t bp_nl_langinfo(int32_t item, uint8_t *out, size_t cap) {
    size_t n = sizeof(g_langinfo) / sizeof(g_langinfo[0]);
    size_t i = 0;
    while (i < n && (int32_t)g_langinfo[i].item != item) { i++; }
    if (i == n) { return -1; }
    pthread_mutex_lock(&g_locale_mu);
    const char *s = nl_langinfo((nl_item)item);
    if (s == NULL) { s = ""; }
    int32_t len;
    if (item == ALT_DIGITS && *s != '\0') {
        len = bp_join_langinfo(s, 100, out, cap);
    } else if (item == ERA && *s != '\0') {
        len = bp_join_langinfo(s, SIZE_MAX, out, cap);
    } else {
        len = bp_copy_text(s, out, cap);
    }
    pthread_mutex_unlock(&g_locale_mu);
    return len;
}

/* The strings below end in a NUL that their length includes; a length of 0
 * stands for NULL. libintl returns pointers into storage that a call on
 * another thread may free, so each result is copied under the lock. */

/* Copies `s`, or returns -1 for NULL, then unlocks. Keeps errno. */
static int32_t bp_copy_and_unlock(const char *s, uint8_t *out, size_t cap) {
    int saved = errno;
    int32_t len = s != NULL ? bp_copy_text(s, out, cap) : -1;
    pthread_mutex_unlock(&g_locale_mu);
    errno = saved;
    return len;
}

int32_t bp_dcgettext(const uint8_t *domain, size_t domain_len,
    const uint8_t *msg, size_t msg_len, int32_t category, uint8_t *out,
    size_t cap) {
    (void)msg_len;
    const char *d = domain_len > 0 ? (const char *)domain : NULL;
    pthread_mutex_lock(&g_locale_mu);
    const char *s = dcgettext(d, (const char *)msg, category);
    return bp_copy_and_unlock(s, out, cap);
}

int32_t bp_textdomain(const uint8_t *domain, size_t domain_len, uint8_t *out,
    size_t cap) {
    pthread_mutex_lock(&g_locale_mu);
    const char *s = textdomain(domain_len > 0 ? (const char *)domain : NULL);
    return bp_copy_and_unlock(s, out, cap);
}

int32_t bp_bindtextdomain(const uint8_t *domain, size_t domain_len,
    const uint8_t *dir, size_t dir_len, uint8_t *out, size_t cap) {
    (void)domain_len;
    pthread_mutex_lock(&g_locale_mu);
    const char *s = bindtextdomain((const char *)domain,
        dir_len > 0 ? (const char *)dir : NULL);
    return bp_copy_and_unlock(s, out, cap);
}

/* Returns -1 when no codeset is bound, which is not an error. */
int32_t bp_bind_textdomain_codeset(const uint8_t *domain, size_t domain_len,
    const uint8_t *codeset, size_t codeset_len, uint8_t *out, size_t cap) {
    (void)domain_len;
    pthread_mutex_lock(&g_locale_mu);
    const char *s = bind_textdomain_codeset((const char *)domain,
        codeset_len > 0 ? (const char *)codeset : NULL);
    return bp_copy_and_unlock(s, out, cap);
}

int32_t bp_setlocale(int32_t cat, int32_t has_val, const uint8_t *val,
    size_t vlen, uint8_t *out, size_t ocap) {
    const char *cval = NULL;
    char stack_buf[256];
    char *heap_buf = NULL;
    if (has_val != 0) {
        for (size_t i = 0; i < vlen; i++) {
            if (val[i] == 0) { return -2; }
        }
        if (vlen < sizeof(stack_buf)) {
            if (vlen > 0) { memcpy(stack_buf, val, vlen); }
            stack_buf[vlen] = '\0';
            cval = stack_buf;
        } else {
            heap_buf = (char *)malloc(vlen + 1);
            if (heap_buf == NULL) { return -1; }
            memcpy(heap_buf, val, vlen);
            heap_buf[vlen] = '\0';
            cval = heap_buf;
        }
    }
    pthread_mutex_lock(&g_locale_mu);
    const char *res = setlocale((int)cat, cval);
    int32_t rc = -1;
    if (res != NULL) {
        size_t len = strlen(res);
        if (out != NULL && len <= ocap) {
            if (len > 0) { memcpy(out, res, len); }
            rc = (int32_t)len;
        } else {
            rc = -3;
        }
    }
    pthread_mutex_unlock(&g_locale_mu);
    free(heap_buf);
    return rc;
}

int32_t bp_localeconv(uint8_t *str_out, size_t scap, int32_t *int_out,
    size_t icap) {
    if (str_out == NULL || int_out == NULL || icap < 8) { return -1; }
    pthread_mutex_lock(&g_locale_mu);
    const struct lconv *lc = localeconv();
    size_t pos = 0;
    int fail = 0;
    if (lc == NULL) {
        fail = 1;
    } else {
        if (bp_pack_str(str_out, scap, &pos, lc->decimal_point) != 0) { fail = 1; }
        if (bp_pack_str(str_out, scap, &pos, lc->thousands_sep) != 0) { fail = 1; }
        if (bp_pack_str(str_out, scap, &pos, lc->grouping) != 0) { fail = 1; }
        if (bp_pack_str(str_out, scap, &pos, lc->int_curr_symbol) != 0) { fail = 1; }
        if (bp_pack_str(str_out, scap, &pos, lc->currency_symbol) != 0) { fail = 1; }
        if (bp_pack_str(str_out, scap, &pos, lc->mon_decimal_point) != 0) { fail = 1; }
        if (bp_pack_str(str_out, scap, &pos, lc->mon_thousands_sep) != 0) { fail = 1; }
        if (bp_pack_str(str_out, scap, &pos, lc->mon_grouping) != 0) { fail = 1; }
        if (bp_pack_str(str_out, scap, &pos, lc->positive_sign) != 0) { fail = 1; }
        if (bp_pack_str(str_out, scap, &pos, lc->negative_sign) != 0) { fail = 1; }
        int_out[0] = (int32_t)(unsigned char)lc->int_frac_digits;
        int_out[1] = (int32_t)(unsigned char)lc->frac_digits;
        int_out[2] = (int32_t)(unsigned char)lc->p_cs_precedes;
        int_out[3] = (int32_t)(unsigned char)lc->p_sep_by_space;
        int_out[4] = (int32_t)(unsigned char)lc->n_cs_precedes;
        int_out[5] = (int32_t)(unsigned char)lc->n_sep_by_space;
        int_out[6] = (int32_t)(unsigned char)lc->p_sign_posn;
        int_out[7] = (int32_t)(unsigned char)lc->n_sign_posn;
    }
    pthread_mutex_unlock(&g_locale_mu);
    return fail ? -1 : (int32_t)pos;
}

int32_t bp_strcoll(const uint8_t *a, size_t alen, const uint8_t *b,
    size_t blen) {
    char *ca = (char *)malloc(alen + 1);
    char *cb = (char *)malloc(blen + 1);
    if (ca == NULL || cb == NULL) {
        free(ca);
        free(cb);
        return 0;
    }
    if (alen > 0) { memcpy(ca, a, alen); }
    ca[alen] = '\0';
    if (blen > 0) { memcpy(cb, b, blen); }
    cb[blen] = '\0';
    pthread_mutex_lock(&g_locale_mu);
    int r = strcoll(ca, cb);
    pthread_mutex_unlock(&g_locale_mu);
    free(ca);
    free(cb);
    return (int32_t)r;
}

int32_t bp_strxfrm(const uint8_t *a, size_t alen, uint8_t *out, size_t ocap) {
    char *ca = (char *)malloc(alen + 1);
    if (ca == NULL) { return -1; }
    if (alen > 0) { memcpy(ca, a, alen); }
    ca[alen] = '\0';
    pthread_mutex_lock(&g_locale_mu);
    size_t need = strxfrm((char *)out, ca, ocap);
    pthread_mutex_unlock(&g_locale_mu);
    free(ca);
    if (need > 0x7FFFFFFFu) { return -1; }
    return (int32_t)need;
}

/* ---- *at / dir_fd / scandir / Linux posix extensions ------------------ */

static char *bp_dup_cstr(const uint8_t *s, size_t slen, char *stack_buf,
    size_t scap) {
    for (size_t i = 0; i < slen; i++) {
        if (s[i] == 0) { errno = EINVAL; return NULL; }
    }
    char *cs = stack_buf;
    if (slen >= scap) {
        cs = (char *)malloc(slen + 1);
        if (cs == NULL) { errno = ENOMEM; return NULL; }
    }
    if (slen > 0) { memcpy(cs, s, slen); }
    cs[slen] = '\0';
    return cs;
}

static char *bp_dup_cpath(const uint8_t *path, size_t plen, char *stack_buf,
    size_t scap) {
    if (plen == 0) { errno = ENOENT; return NULL; }
    return bp_dup_cstr(path, plen, stack_buf, scap);
}

int32_t bp_openat(int32_t dirfd, const uint8_t *path, size_t plen,
    int32_t flags, uint32_t mode) {
    char sb[4096];
    char *cp = bp_dup_cpath(path, plen, sb, sizeof(sb));
    if (cp == NULL) { return -1; }
    int dfd = (dirfd == -100) ? AT_FDCWD : (int)dirfd;
    int fd;
    do {
        fd = openat(dfd, cp, (int)flags | O_CLOEXEC, (mode_t)mode);
    } while (fd < 0 && errno == EINTR);
    int saved = errno;
    if (cp != sb) { free(cp); }
    errno = saved;
    return (int32_t)fd;
}

int32_t bp_unlinkat(int32_t dirfd, const uint8_t *path, size_t plen,
    int32_t is_dir) {
    char sb[4096];
    char *cp = bp_dup_cpath(path, plen, sb, sizeof(sb));
    if (cp == NULL) { return -1; }
    int dfd = (dirfd == -100) ? AT_FDCWD : (int)dirfd;
    int rc = unlinkat(dfd, cp, is_dir ? AT_REMOVEDIR : 0);
    int saved = errno;
    if (cp != sb) { free(cp); }
    errno = saved;
    return (rc < 0) ? -1 : 0;
}

int32_t bp_mkdirat(int32_t dirfd, const uint8_t *path, size_t plen,
    uint32_t mode) {
    char sb[4096];
    char *cp = bp_dup_cpath(path, plen, sb, sizeof(sb));
    if (cp == NULL) { return -1; }
    int dfd = (dirfd == -100) ? AT_FDCWD : (int)dirfd;
    int rc = mkdirat(dfd, cp, (mode_t)mode);
    int saved = errno;
    if (cp != sb) { free(cp); }
    errno = saved;
    return (rc < 0) ? -1 : 0;
}

int32_t bp_renameat(int32_t odfd, const uint8_t *op, size_t olen,
    int32_t ndfd, const uint8_t *np, size_t nlen) {
    char sb1[4096], sb2[4096];
    char *c1 = bp_dup_cpath(op, olen, sb1, sizeof(sb1));
    if (c1 == NULL) { return -1; }
    char *c2 = bp_dup_cpath(np, nlen, sb2, sizeof(sb2));
    if (c2 == NULL) {
        int saved = errno;
        if (c1 != sb1) { free(c1); }
        errno = saved;
        return -1;
    }
    int d1 = (odfd == -100) ? AT_FDCWD : (int)odfd;
    int d2 = (ndfd == -100) ? AT_FDCWD : (int)ndfd;
    int rc = renameat(d1, c1, d2, c2);
    int saved = errno;
    if (c1 != sb1) { free(c1); }
    if (c2 != sb2) { free(c2); }
    errno = saved;
    return (rc < 0) ? -1 : 0;
}

int32_t bp_linkat(int32_t odfd, const uint8_t *op, size_t olen,
    int32_t ndfd, const uint8_t *np, size_t nlen, int32_t follow) {
    char sb1[4096], sb2[4096];
    char *c1 = bp_dup_cpath(op, olen, sb1, sizeof(sb1));
    if (c1 == NULL) { return -1; }
    char *c2 = bp_dup_cpath(np, nlen, sb2, sizeof(sb2));
    if (c2 == NULL) {
        int saved = errno;
        if (c1 != sb1) { free(c1); }
        errno = saved;
        return -1;
    }
    int d1 = (odfd == -100) ? AT_FDCWD : (int)odfd;
    int d2 = (ndfd == -100) ? AT_FDCWD : (int)ndfd;
    int rc = linkat(d1, c1, d2, c2, follow ? AT_SYMLINK_FOLLOW : 0);
    int saved = errno;
    if (c1 != sb1) { free(c1); }
    if (c2 != sb2) { free(c2); }
    errno = saved;
    return (rc < 0) ? -1 : 0;
}

int32_t bp_symlinkat(const uint8_t *target, size_t tlen, int32_t dirfd,
    const uint8_t *lp, size_t llen) {
    char sb1[4096], sb2[4096];
    char *c1 = bp_dup_cpath(target, tlen, sb1, sizeof(sb1));
    if (c1 == NULL) { return -1; }
    char *c2 = bp_dup_cpath(lp, llen, sb2, sizeof(sb2));
    if (c2 == NULL) {
        int saved = errno;
        if (c1 != sb1) { free(c1); }
        errno = saved;
        return -1;
    }
    int dfd = (dirfd == -100) ? AT_FDCWD : (int)dirfd;
    int rc = symlinkat(c1, dfd, c2);
    int saved = errno;
    if (c1 != sb1) { free(c1); }
    if (c2 != sb2) { free(c2); }
    errno = saved;
    return (rc < 0) ? -1 : 0;
}

int32_t bp_readlinkat(int32_t dirfd, const uint8_t *path, size_t plen,
    uint8_t *out, size_t ocap) {
    char sb[4096];
    char *cp = bp_dup_cpath(path, plen, sb, sizeof(sb));
    if (cp == NULL) { return -1; }
    int dfd = (dirfd == -100) ? AT_FDCWD : (int)dirfd;
    ssize_t n = readlinkat(dfd, cp, (char *)out, ocap);
    int saved = errno;
    if (cp != sb) { free(cp); }
    errno = saved;
    if (n < 0) { return -1; }
    return (int32_t)n;
}

int32_t bp_faccessat(int32_t dirfd, const uint8_t *path, size_t plen,
    int32_t mode, int32_t eff_ids, int32_t follow) {
    char sb[4096];
    char *cp = bp_dup_cpath(path, plen, sb, sizeof(sb));
    if (cp == NULL) { return 0; }
    int dfd = (dirfd == -100) ? AT_FDCWD : (int)dirfd;
    int flags = (eff_ids ? AT_EACCESS : 0) | (follow ? 0 : AT_SYMLINK_NOFOLLOW);
    int rc = faccessat(dfd, cp, (int)mode, flags);
    int saved = errno;
    if (cp != sb) { free(cp); }
    errno = saved;
    return (rc == 0) ? 1 : 0;
}

int32_t bp_mkfifoat(int32_t dirfd, const uint8_t *path, size_t plen,
    uint32_t mode) {
    char sb[4096];
    char *cp = bp_dup_cpath(path, plen, sb, sizeof(sb));
    if (cp == NULL) { return -1; }
    int dfd = (dirfd == -100) ? AT_FDCWD : (int)dirfd;
    int rc = mkfifoat(dfd, cp, (mode_t)mode);
    int saved = errno;
    if (cp != sb) { free(cp); }
    errno = saved;
    return (rc < 0) ? -1 : 0;
}

int32_t bp_mknodat(int32_t dirfd, const uint8_t *path, size_t plen,
    uint32_t mode, uint64_t dev) {
    char sb[4096];
    char *cp = bp_dup_cpath(path, plen, sb, sizeof(sb));
    if (cp == NULL) { return -1; }
    int dfd = (dirfd == -100) ? AT_FDCWD : (int)dirfd;
    int rc = mknodat(dfd, cp, (mode_t)mode, (dev_t)dev);
    int saved = errno;
    if (cp != sb) { free(cp); }
    errno = saved;
    return (rc < 0) ? -1 : 0;
}

/* Record any standard fds (0, 1, 2) that were closed at exec time before the
 * Rust/Blood CRT startup opens /dev/null onto them (sanitize_standard_fds). */
static unsigned int bp_closed_stdio_mask = 0;

__attribute__((constructor(101)))
static void bp_record_closed_stdio(void) {
    int saved = errno;
    for (int fd = 0; fd < 3; fd++) {
        errno = 0;
        if (fcntl(fd, F_GETFD) < 0 && errno == EBADF) {
            bp_closed_stdio_mask |= (1u << (unsigned int)fd);
        }
    }
    errno = saved;
}

void bp_restore_closed_stdio(void) {
    unsigned int mask = bp_closed_stdio_mask;
    if (mask == 0) { return; }
    bp_closed_stdio_mask = 0;
    struct stat null_st;
    if (stat("/dev/null", &null_st) != 0) { return; }
    for (int fd = 0; fd < 3; fd++) {
        if ((mask & (1u << (unsigned int)fd)) == 0) { continue; }
        struct stat fd_st;
        if (fstat(fd, &fd_st) == 0 && fd_st.st_dev == null_st.st_dev
            && fd_st.st_ino == null_st.st_ino) {
            close(fd);
        }
    }
}

int32_t bp_scandir(const uint8_t *path, size_t plen, int32_t fd,
    uint8_t *out, size_t ocap, uint8_t *kinds, size_t kcap,
    uint64_t *inos, size_t icap, uint64_t *need_out, size_t ncap) {
    DIR *d = NULL;
    if (fd >= 0) {
        int dfd = fcntl((int)fd, F_DUPFD_CLOEXEC, 0);
        if (dfd < 0) { return -1; }
        d = fdopendir(dfd);
        if (d == NULL) {
            int saved = errno;
            close(dfd);
            errno = saved;
            return -1;
        }
        rewinddir(d);
    } else {
        char sb[4096];
        char *cp = bp_dup_cpath(path, plen, sb, sizeof(sb));
        if (cp == NULL) { return -1; }
        d = opendir(cp);
        int saved = errno;
        if (cp != sb) { free(cp); }
        if (d == NULL) { errno = saved; return -1; }
    }
    size_t total = 0;
    size_t pos = 0;
    size_t count = 0;
    for (;;) {
        errno = 0;
        struct dirent *ent = readdir(d);
        if (ent == NULL) {
            if (errno != 0) {
                int saved = errno;
                closedir(d);
                errno = saved;
                return -1;
            }
            break;
        }
        const char *nm = ent->d_name;
        if (nm[0] == '.' && (nm[1] == '\0'
            || (nm[1] == '.' && nm[2] == '\0'))) {
            continue;
        }
        size_t len = strlen(nm);
        if (out != NULL && pos + len + 1 <= ocap) {
            memcpy(out + pos, nm, len);
            out[pos + len] = '\0';
            pos += len + 1;
        }
        uint8_t k = 0;
        if (ent->d_type == DT_REG) { k = 1; }
        else if (ent->d_type == DT_DIR) { k = 2; }
        else if (ent->d_type == DT_LNK) { k = 3; }
        else if (ent->d_type != DT_UNKNOWN) { k = 4; }
        if (kinds != NULL && count < kcap) {
            kinds[count] = k;
        }
        if (inos != NULL && count < icap) {
            inos[count] = (uint64_t)ent->d_ino;
        }
        total += len + 1;
        count++;
    }
    closedir(d);
    if (need_out != NULL && ncap >= 2) {
        need_out[0] = (uint64_t)total;
        need_out[1] = (uint64_t)count;
    }
    return 0;
}

int32_t bp_unshare(int32_t flags) {
    return (unshare((int)flags) == 0) ? 0 : -1;
}

int32_t bp_setns(int32_t fd, int32_t nstype) {
    return (setns((int)fd, (int)nstype) == 0) ? 0 : -1;
}

int32_t bp_tcsetpgrp(int32_t fd, int32_t pgid) {
    return (tcsetpgrp((int)fd, (pid_t)pgid) == 0) ? 0 : -1;
}

int32_t bp_tcgetpgrp(int32_t fd) {
    pid_t p = tcgetpgrp((int)fd);
    return (p < 0) ? -1 : (int32_t)p;
}

int64_t bp_makedev(int64_t maj, int64_t min) {
    if (maj == -1 && min == -1) { return -1; }
    return (int64_t)makedev((unsigned int)maj, (unsigned int)min);
}

int64_t bp_major(int64_t dev) {
    if (dev == -1) { return -1; }
    return (int64_t)major((dev_t)dev);
}

int64_t bp_minor(int64_t dev) {
    if (dev == -1) { return -1; }
    return (int64_t)minor((dev_t)dev);
}

int32_t bp_eventfd(uint32_t initval, int32_t flags) {
    int fd = eventfd((unsigned int)initval, (int)flags);
    return (fd < 0) ? -1 : (int32_t)fd;
}

int32_t bp_eventfd_read(int32_t fd, uint64_t *out1, size_t cap) {
    eventfd_t v = 0;
    if (eventfd_read((int)fd, &v) != 0) { return -1; }
    if (out1 != NULL && cap >= 1) { out1[0] = (uint64_t)v; }
    return 0;
}

int32_t bp_eventfd_write(int32_t fd, uint64_t val) {
    return (eventfd_write((int)fd, (eventfd_t)val) == 0) ? 0 : -1;
}

int32_t bp_pathconf_path(const uint8_t *path, size_t plen, int32_t name,
    int64_t *out1, size_t cap) {
    char sb[4096];
    char *cp = bp_dup_cpath(path, plen, sb, sizeof(sb));
    if (cp == NULL) { return -1; }
    errno = 0;
    long r = pathconf(cp, (int)name);
    int saved = errno;
    if (cp != sb) { free(cp); }
    if (r == -1 && saved != 0) { errno = saved; return -1; }
    if (out1 != NULL && cap >= 1) { out1[0] = (int64_t)r; }
    return 0;
}

int32_t bp_fpathconf(int32_t fd, int32_t name, int64_t *out1, size_t cap) {
    errno = 0;
    long r = fpathconf((int)fd, (int)name);
    if (r == -1 && errno != 0) { return -1; }
    if (out1 != NULL && cap >= 1) { out1[0] = (int64_t)r; }
    return 0;
}

int32_t bp_sendfile(int32_t out_fd, int32_t in_fd, int32_t has_off,
    int64_t off, uint64_t count, int64_t *out1, size_t cap) {
    off_t o = (off_t)off;
    ssize_t n;
    do {
        n = sendfile((int)out_fd, (int)in_fd, has_off ? &o : NULL,
            (size_t)count);
    } while (n < 0 && errno == EINTR);
    if (n < 0) { return -1; }
    if (out1 != NULL && cap >= 1) { out1[0] = (int64_t)n; }
    return 0;
}

int32_t bp_setuid(uint32_t uid) {
    return (setuid((uid_t)uid) == 0) ? 0 : -1;
}

int32_t bp_setgid(uint32_t gid) {
    return (setgid((gid_t)gid) == 0) ? 0 : -1;
}

static char **bp_unpack_strv(const uint8_t *buf, size_t len, int32_t count) {
    if (count < 0) { errno = EINVAL; return NULL; }
    char **vec = (char **)malloc(((size_t)count + 1) * sizeof(char *));
    if (vec == NULL) { errno = ENOMEM; return NULL; }
    size_t pos = 0;
    for (int32_t i = 0; i < count; i++) {
        size_t start = pos;
        while (pos < len && buf[pos] != 0) { pos++; }
        size_t slen = pos - start;
        char *s = (char *)malloc(slen + 1);
        if (s == NULL) {
            for (int32_t j = 0; j < i; j++) { free(vec[j]); }
            free(vec);
            errno = ENOMEM;
            return NULL;
        }
        if (slen > 0) { memcpy(s, buf + start, slen); }
        s[slen] = '\0';
        vec[i] = s;
        if (pos < len) { pos++; }
    }
    vec[count] = NULL;
    return vec;
}

static void bp_free_strv(char **vec) {
    if (vec == NULL) { return; }
    for (size_t i = 0; vec[i] != NULL; i++) { free(vec[i]); }
    free(vec);
}

int32_t bp_execve(int32_t is_fd, int32_t fd, const uint8_t *path, size_t plen,
    const uint8_t *argv_p, size_t alen, int32_t argc, int32_t has_env,
    const uint8_t *env_p, size_t elen, int32_t envc) {
    char **argv = bp_unpack_strv(argv_p, alen, argc);
    if (argv == NULL) { return -1; }
    char **envp = NULL;
    if (has_env) {
        envp = bp_unpack_strv(env_p, elen, envc);
        if (envp == NULL) {
            int saved = errno;
            bp_free_strv(argv);
            errno = saved;
            return -1;
        }
    }
    if (is_fd) {
        fexecve((int)fd, argv, has_env ? envp : environ);
    } else {
        char sb[4096];
        char *cp = bp_dup_cpath(path, plen, sb, sizeof(sb));
        if (cp != NULL) {
            execve(cp, argv, has_env ? envp : environ);
            int saved = errno;
            if (cp != sb) { free(cp); }
            errno = saved;
        }
    }
    int saved = errno;
    bp_free_strv(argv);
    bp_free_strv(envp);
    errno = saved;
    return -1;
}

int32_t bp_spawnve(int32_t mode, const uint8_t *path, size_t plen,
    const uint8_t *argv_p, size_t alen, int32_t argc, int32_t has_env,
    const uint8_t *env_p, size_t elen, int32_t envc, int64_t *out1,
    size_t cap) {
    char sb[4096];
    char *cp = bp_dup_cpath(path, plen, sb, sizeof(sb));
    if (cp == NULL) { return -1; }
    char **argv = bp_unpack_strv(argv_p, alen, argc);
    if (argv == NULL) {
        int saved = errno;
        if (cp != sb) { free(cp); }
        errno = saved;
        return -1;
    }
    char **envp = NULL;
    if (has_env) {
        envp = bp_unpack_strv(env_p, elen, envc);
        if (envp == NULL) {
            int saved = errno;
            if (cp != sb) { free(cp); }
            bp_free_strv(argv);
            errno = saved;
            return -1;
        }
    }
    pid_t pid = 0;
    int rc;
    if (has_env) {
        rc = posix_spawn(&pid, cp, NULL, NULL, argv, envp);
    } else {
        bp_env_lock();
        rc = posix_spawn(&pid, cp, NULL, NULL, argv, environ);
        bp_env_unlock();
    }
    if (cp != sb) { free(cp); }
    bp_free_strv(argv);
    bp_free_strv(envp);
    if (rc != 0) {
        errno = rc;
        return -1;
    }
    if (mode == 1) { /* P_NOWAIT / P_NOWAITO */
        if (out1 != NULL && cap >= 1) { out1[0] = (int64_t)pid; }
        return 0;
    }
    int status = 0;
    pid_t wrc;
    do {
        wrc = waitpid(pid, &status, 0);
    } while (wrc < 0 && errno == EINTR);
    if (wrc < 0) { return -1; }
    int64_t res = 0;
    if (WIFEXITED(status)) {
        res = (int64_t)WEXITSTATUS(status);
    } else if (WIFSIGNALED(status)) {
        res = -(int64_t)WTERMSIG(status);
    }
    if (out1 != NULL && cap >= 1) { out1[0] = res; }
    return 0;
}

int32_t bp_fork(void) {
    bp_env_lock();
    pthread_mutex_lock(&g_pw_mu);
    pthread_mutex_lock(&g_gr_mu);
    pthread_mutex_lock(&g_syslog_mu);
    pthread_mutex_lock(&g_locale_mu);
    pid_t pid = fork();
    int saved = errno;
    if (pid == 0) {
        bp_env_reinit_child();
        pthread_mutex_init(&g_pw_mu, NULL);
        pthread_mutex_init(&g_gr_mu, NULL);
        pthread_mutex_init(&g_syslog_mu, NULL);
        pthread_mutex_init(&g_locale_mu, NULL);
        bp_signal_reset_child();
        return 0;
    }
    pthread_mutex_unlock(&g_locale_mu);
    pthread_mutex_unlock(&g_syslog_mu);
    pthread_mutex_unlock(&g_gr_mu);
    pthread_mutex_unlock(&g_pw_mu);
    bp_env_unlock();
    if (pid < 0) {
        errno = saved;
        return -1;
    }
    return (int32_t)pid;
}

int32_t bp_forkpty(int32_t *out_fd, size_t cap) {
    int master = posix_openpt(O_RDWR | O_NOCTTY | O_CLOEXEC);
    if (master < 0) { return -1; }
    if (grantpt(master) != 0 || unlockpt(master) != 0) {
        int saved = errno;
        close(master);
        errno = saved;
        return -1;
    }
    char name[256];
    if (ptsname_r(master, name, sizeof(name)) != 0) {
        int saved = errno;
        close(master);
        errno = saved;
        return -1;
    }
    int slave = open(name, O_RDWR | O_NOCTTY);
    if (slave < 0) {
        int saved = errno;
        close(master);
        errno = saved;
        return -1;
    }
    bp_env_lock();
    pthread_mutex_lock(&g_pw_mu);
    pthread_mutex_lock(&g_gr_mu);
    pthread_mutex_lock(&g_syslog_mu);
    pthread_mutex_lock(&g_locale_mu);
    pid_t pid = fork();
    int saved = errno;
    if (pid == 0) {
        bp_env_reinit_child();
        pthread_mutex_init(&g_pw_mu, NULL);
        pthread_mutex_init(&g_gr_mu, NULL);
        pthread_mutex_init(&g_syslog_mu, NULL);
        pthread_mutex_init(&g_locale_mu, NULL);
        bp_signal_reset_child();
        close(master);
        setsid();
        (void)ioctl(slave, TIOCSCTTY, 0);
        (void)dup2(slave, 0);
        (void)dup2(slave, 1);
        (void)dup2(slave, 2);
        if (slave > 2) { close(slave); }
        if (out_fd != NULL && cap >= 1) { out_fd[0] = -1; }
        return 0;
    }
    pthread_mutex_unlock(&g_locale_mu);
    pthread_mutex_unlock(&g_syslog_mu);
    pthread_mutex_unlock(&g_gr_mu);
    pthread_mutex_unlock(&g_pw_mu);
    bp_env_unlock();
    close(slave);
    if (pid < 0) {
        close(master);
        errno = saved;
        return -1;
    }
    if (out_fd != NULL && cap >= 1) { out_fd[0] = master; }
    return (int32_t)pid;
}

int32_t bp_waitpid(int32_t pid, int32_t opts, int32_t *out_status, size_t cap) {
    int st = 0;
    pid_t rc = waitpid((pid_t)pid, &st, (int)opts);
    if (rc < 0) { return -1; }
    if (out_status != NULL && cap >= 1) { out_status[0] = (int32_t)st; }
    return (int32_t)rc;
}

/* ---- Phase 1B POSIX syscalls ------------------------------------------ */

int32_t bp_getresuid(uint32_t *out3, size_t cap) {
    uid_t r = 0, e = 0, s = 0;
    if (getresuid(&r, &e, &s) != 0) { return -1; }
    if (out3 != NULL && cap >= 3) {
        out3[0] = (uint32_t)r; out3[1] = (uint32_t)e; out3[2] = (uint32_t)s;
    }
    return 0;
}

int32_t bp_getresgid(uint32_t *out3, size_t cap) {
    gid_t r = 0, e = 0, s = 0;
    if (getresgid(&r, &e, &s) != 0) { return -1; }
    if (out3 != NULL && cap >= 3) {
        out3[0] = (uint32_t)r; out3[1] = (uint32_t)e; out3[2] = (uint32_t)s;
    }
    return 0;
}

int32_t bp_setresuid(uint32_t r, uint32_t e, uint32_t s) {
    return setresuid((uid_t)r, (uid_t)e, (uid_t)s) == 0 ? 0 : -1;
}

int32_t bp_setresgid(uint32_t r, uint32_t e, uint32_t s) {
    return setresgid((gid_t)r, (gid_t)e, (gid_t)s) == 0 ? 0 : -1;
}

int32_t bp_setreuid(uint32_t r, uint32_t e) {
    return setreuid((uid_t)r, (uid_t)e) == 0 ? 0 : -1;
}

int32_t bp_setregid(uint32_t r, uint32_t e) {
    return setregid((gid_t)r, (gid_t)e) == 0 ? 0 : -1;
}

int32_t bp_seteuid(uint32_t e) {
    return seteuid((uid_t)e) == 0 ? 0 : -1;
}

int32_t bp_setegid(uint32_t e) {
    return setegid((gid_t)e) == 0 ? 0 : -1;
}

int32_t bp_getgrouplist(const uint8_t *user, size_t ulen, uint32_t gid,
    uint32_t *out, size_t cap, int32_t *need1, size_t ncap) {
    char sb[256];
    char *cu = bp_dup_cpath(user, ulen, sb, sizeof(sb));
    if (cu == NULL) { return -1; }
    int ng = (int)(cap > 65536 ? 65536 : cap);
    gid_t *gbuf = NULL;
    if (ng > 0) {
        gbuf = (gid_t *)malloc((size_t)ng * sizeof(gid_t));
        if (gbuf == NULL) {
            if (cu != sb) { free(cu); }
            errno = ENOMEM;
            return -1;
        }
    }
    int rc = getgrouplist(cu, (gid_t)gid, gbuf, &ng);
    if (cu != sb) { free(cu); }
    if (rc < 0) {
        free(gbuf);
        if (ng > (int)cap && need1 != NULL && ncap >= 1) {
            need1[0] = (int32_t)ng;
            return 0; /* retry with need1[0] */
        }
        errno = EINVAL;
        return -1;
    }
    for (int i = 0; i < ng && (size_t)i < cap; i++) {
        out[i] = (uint32_t)gbuf[i];
    }
    free(gbuf);
    if (need1 != NULL && ncap >= 1) { need1[0] = 0; }
    return (int32_t)ng;
}

int32_t bp_setpgid(int32_t pid, int32_t pgrp) {
    return setpgid((pid_t)pid, (pid_t)pgrp) == 0 ? 0 : -1;
}

int32_t bp_killpg(int32_t pgid, int32_t sig) {
    return killpg((pid_t)pgid, (int)sig) == 0 ? 0 : -1;
}

int32_t bp_chroot(const uint8_t *path, size_t plen) {
    char sb[4096];
    char *cp = bp_dup_cpath(path, plen, sb, sizeof(sb));
    if (cp == NULL) { return -1; }
    int rc = chroot(cp);
    int saved = errno;
    if (cp != sb) { free(cp); }
    if (rc != 0) { errno = saved; return -1; }
    return 0;
}

int32_t bp_ctermid(uint8_t *out, size_t cap) {
    char buf[L_ctermid + 1];
    memset(buf, 0, sizeof(buf));
    char *r = ctermid(buf);
    if (r == NULL) { return 0; }
    size_t n = strlen(r);
    if (n > cap) { n = cap; }
    if (out != NULL && n > 0) { memcpy(out, r, n); }
    return (int32_t)n;
}

int32_t bp_getlogin(uint8_t *out, size_t cap) {
    char buf[256];
    int rc = getlogin_r(buf, sizeof(buf));
    if (rc != 0) { errno = rc; return -1; }
    size_t n = strlen(buf);
    if (n > cap) { n = cap; }
    if (out != NULL && n > 0) { memcpy(out, buf, n); }
    return (int32_t)n;
}

int32_t bp_system(const uint8_t *cmd, size_t clen) {
    char sb[4096];
    char *cc = bp_dup_cstr(cmd, clen, sb, sizeof(sb));
    if (cc == NULL) { return -1; }
    int rc = system(cc);
    int saved = errno;
    if (cc != sb) { free(cc); }
    if (rc < 0) { errno = saved; return -1; }
    return (int32_t)rc;
}

void bp_closerange(int32_t fd_low, int32_t fd_high) {
    if (fd_low < 0) { fd_low = 0; }
    if (fd_low >= fd_high) { return; }
#ifdef __NR_close_range
    if (syscall(__NR_close_range, (unsigned int)fd_low,
            (unsigned int)(fd_high - 1), 0U) == 0) {
        return;
    }
#endif
    for (int fd = fd_low; fd < fd_high; fd++) {
        (void)close(fd);
    }
}

int32_t bp_posix_lockf(int32_t fd, int32_t cmd, int64_t len) {
    return lockf((int)fd, (int)cmd, (off_t)len) == 0 ? 0 : -1;
}

int64_t bp_getrandom(uint8_t *out, size_t cap, uint32_t flags) {
    ssize_t n = getrandom(out, cap, (unsigned int)flags);
    return (int64_t)n;
}

int32_t bp_memfd_create(const uint8_t *name, size_t nlen, uint32_t flags) {
    char sb[256];
    char *cn = bp_dup_cstr(name, nlen, sb, sizeof(sb));
    if (cn == NULL) { return -1; }
    int fd = memfd_create(cn, (unsigned int)flags);
    int saved = errno;
    if (cn != sb) { free(cn); }
    if (fd < 0) { errno = saved; return -1; }
    return (int32_t)fd;
}

int32_t bp_setsid(void) {
    pid_t sid = setsid();
    return (sid < 0) ? -1 : (int32_t)sid;
}

int32_t bp_getsid(int32_t pid) {
    pid_t sid = getsid((pid_t)pid);
    return (sid < 0) ? -1 : (int32_t)sid;
}

int32_t bp_setpgrp(void) {
    return setpgid(0, 0) == 0 ? 0 : -1;
}

int32_t bp_setgroups(const uint32_t *groups, size_t ngroups) {
    _Static_assert(sizeof(gid_t) == sizeof(uint32_t), "gid_t size");
    return setgroups(ngroups, (const gid_t *)groups) == 0 ? 0 : -1;
}

int32_t bp_initgroups(const uint8_t *user, size_t ulen, uint32_t gid) {
    char sb[256];
    char *cu = bp_dup_cstr(user, ulen, sb, sizeof(sb));
    if (cu == NULL) { return -1; }
    int rc = initgroups(cu, (gid_t)gid);
    int saved = errno;
    if (cu != sb) { free(cu); }
    if (rc != 0) { errno = saved; return -1; }
    return 0;
}

int32_t bp_login_tty(int32_t fd) {
    (void)setsid();
    if (ioctl((int)fd, TIOCSCTTY, (char *)NULL) == -1) {
        return -1;
    }
    while (dup2((int)fd, 0) == -1 && errno == EINTR) {}
    while (dup2((int)fd, 1) == -1 && errno == EINTR) {}
    while (dup2((int)fd, 2) == -1 && errno == EINTR) {}
    if (fd > 2) { (void)close((int)fd); }
    return 0;
}

int64_t bp_preadv_buf(int32_t fd, uint8_t *buf, size_t len, int32_t has_off,
    int64_t off, int32_t flags) {
    struct iovec iov;
    iov.iov_base = buf;
    iov.iov_len = len;
    ssize_t n;
    if (!has_off) {
        n = readv((int)fd, &iov, 1);
    } else if (flags != 0) {
        n = preadv2((int)fd, &iov, 1, (off_t)off, (int)flags);
    } else {
        n = preadv((int)fd, &iov, 1, (off_t)off);
    }
    return (int64_t)n;
}

int64_t bp_pwritev_buf(int32_t fd, const uint8_t *buf, size_t len,
    int32_t has_off, int64_t off, int32_t flags) {
    struct iovec iov;
    iov.iov_base = (void *)(uintptr_t)buf;
    iov.iov_len = len;
    ssize_t n;
    if (!has_off) {
        n = writev((int)fd, &iov, 1);
    } else if (flags != 0) {
        n = pwritev2((int)fd, &iov, 1, (off_t)off, (int)flags);
    } else {
        n = pwritev((int)fd, &iov, 1, (off_t)off);
    }
    return (int64_t)n;
}

int32_t bp_posix_fadvise(int32_t fd, int64_t off, int64_t len, int32_t advice) {
    int rc = posix_fadvise((int)fd, (off_t)off, (off_t)len, (int)advice);
    if (rc != 0) { errno = rc; return -1; }
    return 0;
}

int32_t bp_posix_fallocate(int32_t fd, int64_t off, int64_t len) {
    int rc = posix_fallocate((int)fd, (off_t)off, (off_t)len);
    if (rc != 0) { errno = rc; return -1; }
    return 0;
}

int64_t bp_copy_file_range(int32_t src, int32_t dst, uint64_t count,
    int32_t has_off_src, int64_t off_src, int32_t has_off_dst, int64_t off_dst) {
    off_t os = (off_t)off_src;
    off_t od = (off_t)off_dst;
    ssize_t n = copy_file_range((int)src, has_off_src ? &os : NULL,
        (int)dst, has_off_dst ? &od : NULL, (size_t)count, 0U);
    return (int64_t)n;
}

int64_t bp_splice(int32_t src, int32_t dst, uint64_t count,
    int32_t has_off_src, int64_t off_src, int32_t has_off_dst, int64_t off_dst,
    uint32_t flags) {
    off_t os = (off_t)off_src;
    off_t od = (off_t)off_dst;
    ssize_t n = splice((int)src, has_off_src ? &os : NULL,
        (int)dst, has_off_dst ? &od : NULL, (size_t)count, (unsigned int)flags);
    return (int64_t)n;
}

int32_t bp_confstr(int32_t name, uint8_t *out, size_t cap) {
    errno = 0;
    size_t n = confstr((int)name, (char *)out, cap);
    if (n == 0) {
        if (errno != 0) { return -1; }
        return 0; /* no configuration-defined value -> None */
    }
    return (int32_t)n;
}

int32_t bp_waitid(int32_t idtype, int32_t id, int32_t options,
    int64_t *out5, size_t cap) {
    siginfo_t si;
    memset(&si, 0, sizeof(si));
    if (waitid((idtype_t)idtype, (id_t)id, &si, (int)options) != 0) {
        return -1;
    }
    if (si.si_pid == 0) {
        return 1; /* WNOHANG with no child ready -> None */
    }
    if (out5 != NULL && cap >= 5) {
        out5[0] = (int64_t)si.si_pid;
        out5[1] = (int64_t)si.si_uid;
        out5[2] = (int64_t)si.si_signo;
        out5[3] = (int64_t)si.si_status;
        out5[4] = (int64_t)si.si_code;
    }
    return 0;
}

int32_t bp_wait4(int32_t pid, int32_t options, int32_t *out_st, size_t st_cap,
    int64_t *out18, size_t r_cap) {
    int st = 0;
    struct rusage ru;
    memset(&ru, 0, sizeof(ru));
    pid_t rc = wait4((pid_t)pid, &st, (int)options, &ru);
    if (rc < 0) { return -1; }
    if (out_st != NULL && st_cap >= 1) { out_st[0] = (int32_t)st; }
    if (out18 != NULL && r_cap >= 18) {
        out18[0] = (int64_t)ru.ru_utime.tv_sec;
        out18[1] = (int64_t)ru.ru_utime.tv_usec;
        out18[2] = (int64_t)ru.ru_stime.tv_sec;
        out18[3] = (int64_t)ru.ru_stime.tv_usec;
        out18[4] = (int64_t)ru.ru_maxrss;
        out18[5] = (int64_t)ru.ru_ixrss;
        out18[6] = (int64_t)ru.ru_idrss;
        out18[7] = (int64_t)ru.ru_isrss;
        out18[8] = (int64_t)ru.ru_minflt;
        out18[9] = (int64_t)ru.ru_majflt;
        out18[10] = (int64_t)ru.ru_nswap;
        out18[11] = (int64_t)ru.ru_inblock;
        out18[12] = (int64_t)ru.ru_oublock;
        out18[13] = (int64_t)ru.ru_msgsnd;
        out18[14] = (int64_t)ru.ru_msgrcv;
        out18[15] = (int64_t)ru.ru_nsignals;
        out18[16] = (int64_t)ru.ru_nvcsw;
        out18[17] = (int64_t)ru.ru_nivcsw;
    }
    return (int32_t)rc;
}

int64_t bp_listxattr(int32_t is_fd, int32_t fd, const uint8_t *path,
    size_t plen, int32_t follow, uint8_t *out, size_t cap) {
    if (is_fd) {
        return (int64_t)flistxattr((int)fd, (char *)out, cap);
    }
    char sb[4096];
    char *cp = bp_dup_cpath(path, plen, sb, sizeof(sb));
    if (cp == NULL) { return -1; }
    ssize_t n = follow ? listxattr(cp, (char *)out, cap)
                       : llistxattr(cp, (char *)out, cap);
    int saved = errno;
    if (cp != sb) { free(cp); }
    if (n < 0) { errno = saved; return -1; }
    return (int64_t)n;
}

int64_t bp_getxattr(int32_t is_fd, int32_t fd, const uint8_t *path,
    size_t plen, const uint8_t *attr, size_t alen, int32_t follow,
    uint8_t *out, size_t cap) {
    char ab[512];
    char *ca = bp_dup_cpath(attr, alen, ab, sizeof(ab));
    if (ca == NULL) { return -1; }
    ssize_t n;
    int saved;
    if (is_fd) {
        n = fgetxattr((int)fd, ca, out, cap);
        saved = errno;
    } else {
        char sb[4096];
        char *cp = bp_dup_cpath(path, plen, sb, sizeof(sb));
        if (cp == NULL) {
            saved = errno;
            if (ca != ab) { free(ca); }
            errno = saved;
            return -1;
        }
        n = follow ? getxattr(cp, ca, out, cap) : lgetxattr(cp, ca, out, cap);
        saved = errno;
        if (cp != sb) { free(cp); }
    }
    if (ca != ab) { free(ca); }
    if (n < 0) { errno = saved; return -1; }
    return (int64_t)n;
}

int32_t bp_setxattr(int32_t is_fd, int32_t fd, const uint8_t *path,
    size_t plen, const uint8_t *attr, size_t alen, const uint8_t *val,
    size_t vlen, int32_t flags, int32_t follow) {
    char ab[512];
    char *ca = bp_dup_cpath(attr, alen, ab, sizeof(ab));
    if (ca == NULL) { return -1; }
    int rc;
    int saved;
    if (is_fd) {
        rc = fsetxattr((int)fd, ca, val, vlen, (int)flags);
        saved = errno;
    } else {
        char sb[4096];
        char *cp = bp_dup_cpath(path, plen, sb, sizeof(sb));
        if (cp == NULL) {
            saved = errno;
            if (ca != ab) { free(ca); }
            errno = saved;
            return -1;
        }
        rc = follow ? setxattr(cp, ca, val, vlen, (int)flags)
                    : lsetxattr(cp, ca, val, vlen, (int)flags);
        saved = errno;
        if (cp != sb) { free(cp); }
    }
    if (ca != ab) { free(ca); }
    if (rc != 0) { errno = saved; return -1; }
    return 0;
}

int32_t bp_removexattr(int32_t is_fd, int32_t fd, const uint8_t *path,
    size_t plen, const uint8_t *attr, size_t alen, int32_t follow) {
    char ab[512];
    char *ca = bp_dup_cpath(attr, alen, ab, sizeof(ab));
    if (ca == NULL) { return -1; }
    int rc;
    int saved;
    if (is_fd) {
        rc = fremovexattr((int)fd, ca);
        saved = errno;
    } else {
        char sb[4096];
        char *cp = bp_dup_cpath(path, plen, sb, sizeof(sb));
        if (cp == NULL) {
            saved = errno;
            if (ca != ab) { free(ca); }
            errno = saved;
            return -1;
        }
        rc = follow ? removexattr(cp, ca) : lremovexattr(cp, ca);
        saved = errno;
        if (cp != sb) { free(cp); }
    }
    if (ca != ab) { free(ca); }
    if (rc != 0) { errno = saved; return -1; }
    return 0;
}

/* Full posix_spawn / posix_spawnp wrapper.
 * fa_ops: 5 int64s per action: (kind: 0=OPEN,1=CLOSE,2=DUP2, a0, a1, a2, a3)
 * For OPEN: a0=fd, a1=path_off_in_fa_paths, a2=oflag, a3=mode.
 * For CLOSE: a0=fd.
 * For DUP2: a0=fd, a1=newfd.
 * opts: [use_path, has_pgroup, pgroup, resetids, setsid,
 *        has_sigmask, sigmask, has_sigdef, sigdef,
 *        has_sched, has_pol, sched_pol, sched_prio] (13 int64s).
 */
int32_t bp_posix_spawn_full(const uint8_t *path, size_t plen,
    const uint8_t *argv_p, size_t alen, int32_t argc,
    const uint8_t *env_p, size_t elen, int32_t envc,
    const int64_t *fa_ops, size_t fa_len,
    const uint8_t *fa_paths, size_t fp_len,
    const int64_t *opts, size_t olen) {
    if (opts == NULL || olen < 13) { errno = EINVAL; return -1; }
    char sb[4096];
    char *cp = bp_dup_cpath(path, plen, sb, sizeof(sb));
    if (cp == NULL) { return -1; }
    char **argv = bp_unpack_strv(argv_p, alen, argc);
    if (argv == NULL) {
        int saved = errno;
        if (cp != sb) { free(cp); }
        errno = saved;
        return -1;
    }
    char **envp = bp_unpack_strv(env_p, elen, envc);
    if (envp == NULL) {
        int saved = errno;
        if (cp != sb) { free(cp); }
        bp_free_strv(argv);
        errno = saved;
        return -1;
    }
    posix_spawn_file_actions_t fa;
    int has_fa = (fa_len >= 5);
    int rc = 0;
    if (has_fa) {
        rc = posix_spawn_file_actions_init(&fa);
        if (rc != 0) { goto fail_env; }
        size_t n_act = fa_len / 5;
        for (size_t i = 0; i < n_act; i++) {
            int64_t kind = fa_ops[i * 5 + 0];
            int64_t a0 = fa_ops[i * 5 + 1];
            int64_t a1 = fa_ops[i * 5 + 2];
            int64_t a2 = fa_ops[i * 5 + 3];
            int64_t a3 = fa_ops[i * 5 + 4];
            if (kind == 0) {
                size_t off = (size_t)a1;
                if (fa_paths == NULL || off >= fp_len) {
                    rc = EINVAL;
                    break;
                }
                const char *fp = (const char *)(fa_paths + off);
                rc = posix_spawn_file_actions_addopen(&fa, (int)a0, fp,
                    (int)a2, (mode_t)a3);
            } else if (kind == 1) {
                rc = posix_spawn_file_actions_addclose(&fa, (int)a0);
            } else if (kind == 2) {
                rc = posix_spawn_file_actions_adddup2(&fa, (int)a0, (int)a1);
            } else {
                rc = EINVAL;
            }
            if (rc != 0) { break; }
        }
        if (rc != 0) {
            posix_spawn_file_actions_destroy(&fa);
            goto fail_env;
        }
    }
    posix_spawnattr_t attr;
    int has_attr = (opts[1] || opts[3] || opts[4] || opts[5] || opts[7] || opts[9]);
    if (has_attr) {
        rc = posix_spawnattr_init(&attr);
        if (rc != 0) {
            if (has_fa) { posix_spawn_file_actions_destroy(&fa); }
            goto fail_env;
        }
        short flags = 0;
        if (opts[1]) {
            flags |= POSIX_SPAWN_SETPGROUP;
            rc = posix_spawnattr_setpgroup(&attr, (pid_t)opts[2]);
        }
        if (rc == 0 && opts[3]) {
            flags |= POSIX_SPAWN_RESETIDS;
        }
#ifdef POSIX_SPAWN_SETSID
        if (rc == 0 && opts[4]) {
            flags |= POSIX_SPAWN_SETSID;
        }
#endif
        if (rc == 0 && opts[5]) {
            sigset_t ss;
            sigemptyset(&ss);
            uint64_t mask = (uint64_t)opts[6];
            for (int s = 1; s < 65; s++) {
                if ((mask & (1ULL << (unsigned)(s - 1))) != 0) {
                    sigaddset(&ss, s);
                }
            }
            flags |= POSIX_SPAWN_SETSIGMASK;
            rc = posix_spawnattr_setsigmask(&attr, &ss);
        }
        if (rc == 0 && opts[7]) {
            sigset_t ss;
            sigemptyset(&ss);
            uint64_t mask = (uint64_t)opts[8];
            for (int s = 1; s < 65; s++) {
                if ((mask & (1ULL << (unsigned)(s - 1))) != 0) {
                    sigaddset(&ss, s);
                }
            }
            flags |= POSIX_SPAWN_SETSIGDEF;
            rc = posix_spawnattr_setsigdefault(&attr, &ss);
        }
        if (rc == 0 && opts[9]) {
            struct sched_param sp;
            memset(&sp, 0, sizeof(sp));
            sp.sched_priority = (int)opts[12];
            if (opts[10]) {
                flags |= POSIX_SPAWN_SETSCHEDULER;
                rc = posix_spawnattr_setschedpolicy(&attr, (int)opts[11]);
            } else {
                flags |= POSIX_SPAWN_SETSCHEDPARAM;
            }
            if (rc == 0) {
                rc = posix_spawnattr_setschedparam(&attr, &sp);
            }
        }
        if (rc == 0) {
            rc = posix_spawnattr_setflags(&attr, flags);
        }
        if (rc != 0) {
            posix_spawnattr_destroy(&attr);
            if (has_fa) { posix_spawn_file_actions_destroy(&fa); }
            goto fail_env;
        }
    }
    pid_t pid = 0;
    if (opts[0]) {
        bp_env_lock();
        rc = posix_spawnp(&pid, cp, has_fa ? &fa : NULL,
            has_attr ? &attr : NULL, argv, envp);
        bp_env_unlock();
    } else {
        rc = posix_spawn(&pid, cp, has_fa ? &fa : NULL,
            has_attr ? &attr : NULL, argv, envp);
    }
    if (has_attr) { posix_spawnattr_destroy(&attr); }
    if (has_fa) { posix_spawn_file_actions_destroy(&fa); }
fail_env:
    if (cp != sb) { free(cp); }
    bp_free_strv(argv);
    bp_free_strv(envp);
    if (rc != 0) {
        errno = rc;
        return -1;
    }
    return (int32_t)pid;
}

int32_t bp_sched_getscheduler(int32_t pid) {
    return (int32_t)sched_getscheduler((pid_t)pid);
}

int32_t bp_sched_setscheduler(int32_t pid, int32_t policy, int32_t prio) {
    struct sched_param sp;
    memset(&sp, 0, sizeof(sp));
    sp.sched_priority = (int)prio;
    return (int32_t)sched_setscheduler((pid_t)pid, (int)policy, &sp);
}

int32_t bp_sched_get_priority_min(int32_t policy) {
    return (int32_t)sched_get_priority_min((int)policy);
}

int32_t bp_sched_get_priority_max(int32_t policy) {
    return (int32_t)sched_get_priority_max((int)policy);
}

int32_t bp_sched_yield(void) {
    return (int32_t)sched_yield();
}

int32_t bp_pipe2(int32_t flags, int32_t *out2, size_t cap) {
    int fds[2] = {-1, -1};
    if (pipe2(fds, (int)flags) != 0) { return -1; }
    if (out2 != NULL && cap >= 2) {
        out2[0] = (int32_t)fds[0];
        out2[1] = (int32_t)fds[1];
    }
    return 0;
}

int32_t bp_nice(int32_t inc, int32_t *out1, size_t cap) {
    errno = 0;
    int rc = nice((int)inc);
    if (rc == -1 && errno != 0) { return -1; }
    if (out1 != NULL && cap >= 1) { out1[0] = (int32_t)rc; }
    return 0;
}

void bp_sync(void) {
    sync();
}

/* ---- _posixsubprocess.fork_exec (async-signal-safe C11) --------------- */

static void bp_write_all_safe(int fd, const char *buf, size_t n) {
    if (fd < 0) { return; }
    size_t off = 0;
    while (off < n) {
        ssize_t w = write(fd, buf + off, n - off);
        if (w < 0) {
            if (errno == EINTR) { continue; }
            break;
        }
        if (w == 0) { break; }
        off += (size_t)w;
    }
}

static void bp_errpipe_write_errno_msg(int errfd, int err_code,
    const char *detail) {
    if (errfd < 0) { return; }
    static const char hex[] = "0123456789abcdef";
    char msg[96];
    size_t pos = 0;
    const char *pfx = "OSError:";
    while (*pfx) { msg[pos++] = *pfx++; }
    unsigned int v = (unsigned int)(err_code < 0 ? 0 : err_code);
    char rev[16];
    size_t rlen = 0;
    if (v == 0) {
        rev[rlen++] = '0';
    } else {
        while (v > 0) {
            rev[rlen++] = hex[v & 0xFU];
            v >>= 4;
        }
    }
    while (rlen > 0) { msg[pos++] = rev[--rlen]; }
    msg[pos++] = ':';
    if (detail != NULL) {
        while (*detail && pos < sizeof(msg)) {
            msg[pos++] = *detail++;
        }
    }
    bp_write_all_safe(errfd, msg, pos);
}

static void bp_errpipe_write_errno(int errfd, int err_code) {
    bp_errpipe_write_errno_msg(errfd, err_code, "");
}

static int bp_fallback_max_fd(void) {
    long max_fd = sysconf(_SC_OPEN_MAX);
    struct rlimit rl;
    if (getrlimit(RLIMIT_NOFILE, &rl) == 0) {
        if (rl.rlim_max == RLIM_INFINITY || rl.rlim_max > 1048576UL) {
            max_fd = 1048576L;
        } else if ((long)rl.rlim_max > max_fd) {
            max_fd = (long)rl.rlim_max;
        }
    }
    if (max_fd < 0 || max_fd > 1048576L) { max_fd = 1048576L; }
    return (int)max_fd;
}

static void bp_close_open_fds_range(int start_fd, int end_fd) {
    if (start_fd >= end_fd) { return; }
#ifdef __NR_close_range
    if (syscall(__NR_close_range, (unsigned int)start_fd,
            (unsigned int)(end_fd - 1), 0U) == 0) {
        return;
    }
#endif
    int cap = bp_fallback_max_fd();
    if (end_fd > cap) { end_fd = cap; }
    for (int fd = start_fd; fd < end_fd; fd++) {
        (void)close(fd);
    }
}

static void bp_close_open_fds_from(int start_fd) {
    if (start_fd < 0) { start_fd = 0; }
#ifdef __NR_close_range
    if (syscall(__NR_close_range, (unsigned int)start_fd, ~0U, 0U) == 0) {
        return;
    }
#endif
    int max_fd = bp_fallback_max_fd();
    for (int fd = start_fd; fd < max_fd; fd++) {
        (void)close(fd);
    }
}

static void bp_close_all_except(const int32_t *keep, size_t nkeep, int errfd) {
    /* Build sorted keep list including errfd (keep is already sorted, <= nkeep).
     * Do not clamp to sysconf(_SC_OPEN_MAX): RLIMIT_NOFILE may have been
     * lowered below already-open fds (issue #21618). */
    int prev = 3;
    size_t ki = 0;
    int err_done = (errfd < 3);
    while (ki < nkeep || !err_done) {
        int next_k = INT_MAX;
        if (ki < nkeep && (int)keep[ki] < next_k) { next_k = (int)keep[ki]; }
        if (!err_done && errfd < next_k) { next_k = errfd; }
        if (next_k == INT_MAX) { break; }
        if (next_k >= 3) {
            if (prev < next_k) {
                bp_close_open_fds_range(prev, next_k);
            }
            if (next_k + 1 > prev) { prev = next_k + 1; }
        }
        if (ki < nkeep && (int)keep[ki] == next_k) { ki++; }
        if (!err_done && errfd == next_k) { err_done = 1; }
    }
    bp_close_open_fds_from(prev);
}

static int bp_fd_in_keep(int fd, const int32_t *keep, size_t nkeep) {
    for (size_t i = 0; i < nkeep; i++) {
        if ((int)keep[i] == fd) { return 1; }
    }
    return 0;
}

static int bp_make_inheritable(int fd) {
    int flags = fcntl(fd, F_GETFD, 0);
    if (flags < 0) { return -1; }
    if ((flags & FD_CLOEXEC) != 0) {
        if (fcntl(fd, F_SETFD, flags & ~FD_CLOEXEC) < 0) { return -1; }
    }
    return 0;
}

/* Shared child-side setup (async-signal-safe).
 * fds10: [p2cread, p2cwrite, c2pread, c2pwrite, errread, errwrite,
 *         errpipe_read, errpipe_write, close_fds, restore_signals]
 * opts8: [call_setsid, pgid_to_set, has_gid, gid, has_uid, uid,
 *         has_groups, umask]
 * Returns updated errpipe_write (>= -1) on success, or -2 on error (after
 * writing errno to errpipe_write).
 */
static int bp_child_setup_core(const int64_t *fds10, const int64_t *opts8,
    const char *cwd, const int32_t *keep, size_t nkeep,
    const uint32_t *groups, size_t ngroups) {
    int p2cread = (int)fds10[0];
    int p2cwrite = (int)fds10[1];
    int c2pread = (int)fds10[2];
    int c2pwrite = (int)fds10[3];
    int errread = (int)fds10[4];
    int errwrite = (int)fds10[5];
    int errpipe_read = (int)fds10[6];
    int errpipe_write = (int)fds10[7];
    int restore_signals = (int)fds10[9];

    if (errpipe_write >= 0) {
        if (errpipe_write <= 2) {
            int old_ep = errpipe_write;
            int moved = fcntl(old_ep, F_DUPFD_CLOEXEC, 3);
            if (moved < 0) {
                bp_errpipe_write_errno_msg(old_ep, errno, "noexec");
                return -2;
            }
            (void)close(old_ep);
            errpipe_write = moved;
        } else {
            (void)fcntl(errpipe_write, F_SETFD, FD_CLOEXEC);
        }
    }

    if (p2cwrite != -1 && close(p2cwrite) != 0) {
        bp_errpipe_write_errno_msg(errpipe_write, errno, "noexec");
        return -2;
    }
    if (c2pread != -1 && close(c2pread) != 0) {
        bp_errpipe_write_errno_msg(errpipe_write, errno, "noexec");
        return -2;
    }
    if (errread != -1 && close(errread) != 0) {
        bp_errpipe_write_errno_msg(errpipe_write, errno, "noexec");
        return -2;
    }
    if (errpipe_read != -1 && close(errpipe_read) != 0) {
        bp_errpipe_write_errno_msg(errpipe_write, errno, "noexec");
        return -2;
    }

    /* Avoid clobbering c2pwrite / errwrite when dup2-ing onto 0 / 1. */
    if (c2pwrite == 0) {
        int moved = fcntl(c2pwrite, F_DUPFD_CLOEXEC, 3);
        if (moved < 0) { bp_errpipe_write_errno_msg(errpipe_write, errno, "noexec"); return -2; }
        c2pwrite = moved;
    }
    if (errwrite == 0 || errwrite == 1) {
        int moved = fcntl(errwrite, F_DUPFD_CLOEXEC, 3);
        if (moved < 0) { bp_errpipe_write_errno_msg(errpipe_write, errno, "noexec"); return -2; }
        errwrite = moved;
    }

    if (p2cread != -1) {
        if (p2cread == 0) {
            if (bp_make_inheritable(0) != 0) {
                bp_errpipe_write_errno_msg(errpipe_write, errno, "noexec"); return -2;
            }
        } else if (dup2(p2cread, 0) < 0) {
            bp_errpipe_write_errno_msg(errpipe_write, errno, "noexec"); return -2;
        }
    }
    if (c2pwrite != -1) {
        if (c2pwrite == 1) {
            if (bp_make_inheritable(1) != 0) {
                bp_errpipe_write_errno_msg(errpipe_write, errno, "noexec"); return -2;
            }
        } else if (dup2(c2pwrite, 1) < 0) {
            bp_errpipe_write_errno_msg(errpipe_write, errno, "noexec"); return -2;
        }
    }
    if (errwrite != -1) {
        if (errwrite == 2) {
            if (bp_make_inheritable(2) != 0) {
                bp_errpipe_write_errno_msg(errpipe_write, errno, "noexec"); return -2;
            }
        } else if (dup2(errwrite, 2) < 0) {
            bp_errpipe_write_errno_msg(errpipe_write, errno, "noexec"); return -2;
        }
    }
    if (p2cread > 2 && !bp_fd_in_keep(p2cread, keep, nkeep)) { (void)close(p2cread); }
    if (c2pwrite > 2 && c2pwrite != p2cread && !bp_fd_in_keep(c2pwrite, keep, nkeep)) {
        (void)close(c2pwrite);
    }
    if (errwrite > 2 && errwrite != p2cread && errwrite != c2pwrite
        && !bp_fd_in_keep(errwrite, keep, nkeep)) {
        (void)close(errwrite);
    }

    if (cwd != NULL && chdir(cwd) != 0) {
        bp_errpipe_write_errno_msg(errpipe_write, errno, "noexec:chdir"); return -2;
    }
    if (opts8[7] != -1) {
        (void)umask((mode_t)opts8[7]);
    }
    if (restore_signals) {
        struct sigaction dfl;
        memset(&dfl, 0, sizeof(dfl));
        dfl.sa_handler = SIG_DFL;
        sigemptyset(&dfl.sa_mask);
        dfl.sa_flags = 0;
#ifdef SIGPIPE
        (void)sigaction(SIGPIPE, &dfl, NULL);
#endif
#ifdef SIGXFZ
        (void)sigaction(SIGXFZ, &dfl, NULL);
#endif
#ifdef SIGXFSZ
        (void)sigaction(SIGXFSZ, &dfl, NULL);
#endif
    }
    if (opts8[0]) {
        if (setsid() < 0) {
            bp_errpipe_write_errno_msg(errpipe_write, errno, "noexec"); return -2;
        }
    }
    if (opts8[1] != -1) {
        if (setpgid(0, (pid_t)opts8[1]) != 0) {
            bp_errpipe_write_errno_msg(errpipe_write, errno, "noexec"); return -2;
        }
    }
    if (opts8[6]) {
        gid_t *garr = NULL;
        /* groups is already uint32_t; on Linux gid_t is uint32_t. */
        _Static_assert(sizeof(gid_t) == sizeof(uint32_t), "gid_t size");
        garr = (gid_t *)(uintptr_t)groups;
        if (setgroups(ngroups, garr) != 0) {
            bp_errpipe_write_errno_msg(errpipe_write, errno, "noexec"); return -2;
        }
    }
    if (opts8[2]) {
        if (setregid((gid_t)opts8[3], (gid_t)opts8[3]) != 0) {
            bp_errpipe_write_errno_msg(errpipe_write, errno, "noexec"); return -2;
        }
    }
    if (opts8[4]) {
        if (setreuid((uid_t)opts8[5], (uid_t)opts8[5]) != 0) {
            bp_errpipe_write_errno_msg(errpipe_write, errno, "noexec"); return -2;
        }
    }
    return errpipe_write;
}

static void bp_child_close_fds(int close_fds, int errpipe_write,
    const int32_t *keep, size_t nkeep) {
    if (close_fds) {
        bp_close_all_except(keep, nkeep, errpipe_write);
    }
    for (size_t i = 0; i < nkeep; i++) {
        int kfd = (int)keep[i];
        if (kfd >= 0 && kfd != errpipe_write) {
            (void)bp_make_inheritable(kfd);
        }
    }
}

void bp_fork_exec_child_close_fds(int32_t close_fds, int32_t errpipe_write,
    const int32_t *keep, size_t nkeep) {
    bp_child_close_fds((int)close_fds, (int)errpipe_write, keep, nkeep);
}

static void bp_child_exec_loop(char **execs, int32_t nexec, char **argv,
    char **envp, int errpipe_write) {
    int saved_errno = 0;
    for (int32_t i = 0; i < nexec; i++) {
        execve(execs[i], argv, envp != NULL ? envp : environ);
        int e = errno;
        if (saved_errno == 0
            || ((saved_errno == ENOENT || saved_errno == ENOTDIR)
                && e != ENOENT && e != ENOTDIR)) {
            saved_errno = e;
        }
    }
    if (saved_errno == 0) { saved_errno = ENOENT; }
    bp_errpipe_write_errno(errpipe_write, saved_errno);
    _exit(255);
}

int32_t bp_fork_exec(
    const uint8_t *exec_p, size_t xlen, int32_t nexec,
    const uint8_t *argv_p, size_t alen, int32_t argc,
    int32_t has_env, const uint8_t *env_p, size_t elen, int32_t envc,
    int32_t has_cwd, const uint8_t *cwd_p, size_t clen,
    const int64_t *fds10, size_t flen,
    const int64_t *opts8, size_t olen,
    const int32_t *keep, size_t nkeep,
    const uint32_t *groups, size_t ngroups) {
    if (fds10 == NULL || flen < 10 || opts8 == NULL || olen < 8) {
        errno = EINVAL;
        return -1;
    }
    char **execs = bp_unpack_strv(exec_p, xlen, nexec);
    if (execs == NULL) { return -1; }
    char **argv = bp_unpack_strv(argv_p, alen, argc);
    if (argv == NULL) {
        int saved = errno;
        bp_free_strv(execs);
        errno = saved;
        return -1;
    }
    char **envp = NULL;
    if (has_env) {
        envp = bp_unpack_strv(env_p, elen, envc);
        if (envp == NULL) {
            int saved = errno;
            bp_free_strv(execs);
            bp_free_strv(argv);
            errno = saved;
            return -1;
        }
    }
    char cwdb[4096];
    char *cwd = NULL;
    if (has_cwd) {
        cwd = bp_dup_cpath(cwd_p, clen, cwdb, sizeof(cwdb));
        if (cwd == NULL) {
            int saved = errno;
            bp_free_strv(execs);
            bp_free_strv(argv);
            bp_free_strv(envp);
            errno = saved;
            return -1;
        }
    }

    bp_env_lock();
    pid_t pid = fork();
    int saved = errno;
    if (pid == 0) {
        int efd = bp_child_setup_core(fds10, opts8, cwd, keep, nkeep,
            groups, ngroups);
        if (efd == -2) { _exit(255); }
        bp_child_close_fds((int)fds10[8], efd, keep, nkeep);
        bp_child_exec_loop(execs, nexec, argv, envp, efd);
        _exit(255);
    }
    bp_env_unlock();

    if (cwd != NULL && cwd != cwdb) { free(cwd); }
    bp_free_strv(execs);
    bp_free_strv(argv);
    bp_free_strv(envp);
    if (pid < 0) {
        errno = saved;
        return -1;
    }
    return (int32_t)pid;
}

int32_t bp_fork_exec_child_setup(
    int32_t has_cwd, const uint8_t *cwd_p, size_t clen,
    const int64_t *fds10, size_t flen,
    const int64_t *opts8, size_t olen,
    const int32_t *keep, size_t nkeep,
    const uint32_t *groups, size_t ngroups) {
    if (fds10 == NULL || flen < 10 || opts8 == NULL || olen < 8) { return -2; }
    char cwdb[4096];
    char *cwd = NULL;
    if (has_cwd) {
        cwd = bp_dup_cpath(cwd_p, clen, cwdb, sizeof(cwdb));
        if (cwd == NULL) {
            bp_errpipe_write_errno((int)fds10[7], errno);
            return -2;
        }
    }
    int efd = bp_child_setup_core(fds10, opts8, cwd, keep, nkeep,
        groups, ngroups);
    if (cwd != NULL && cwd != cwdb) { free(cwd); }
    return (int32_t)efd;
}

void bp_fork_exec_child_exec(
    const uint8_t *exec_p, size_t xlen, int32_t nexec,
    const uint8_t *argv_p, size_t alen, int32_t argc,
    int32_t has_env, const uint8_t *env_p, size_t elen, int32_t envc,
    int32_t errpipe_write) {
    char **execs = bp_unpack_strv(exec_p, xlen, nexec);
    char **argv = bp_unpack_strv(argv_p, alen, argc);
    char **envp = has_env ? bp_unpack_strv(env_p, elen, envc) : NULL;
    if (execs == NULL || argv == NULL || (has_env && envp == NULL)) {
        bp_errpipe_write_errno((int)errpipe_write, ENOMEM);
        _exit(255);
    }
    bp_child_exec_loop(execs, nexec, argv, envp, (int)errpipe_write);
    _exit(255);
}

void bp_exit_raw(int32_t code) {
    _exit((int)code);
}

void bp_abort(void) {
    abort();
}

/* ---- socket sendmsg / recvmsg / CMSG helpers -------------------------- */

int64_t bp_cmsg_len(int64_t len) {
    return (int64_t)CMSG_LEN((size_t)len);
}

int64_t bp_cmsg_space(int64_t len) {
    return (int64_t)CMSG_SPACE((size_t)len);
}

static int bp_build_sockaddr(int32_t addr_fam, const uint8_t *addr_bytes,
    size_t addr_len, int32_t addr_port, uint32_t addr_scope,
    struct sockaddr_storage *ss, socklen_t *slen_out) {
    memset(ss, 0, sizeof(*ss));
    if (addr_fam == AF_INET && addr_bytes != NULL && addr_len > 0) {
        char hbuf[INET_ADDRSTRLEN + 1];
        if (addr_len >= sizeof(hbuf)) { errno = EINVAL; return -1; }
        memcpy(hbuf, addr_bytes, addr_len);
        hbuf[addr_len] = '\0';
        struct sockaddr_in *s4 = (struct sockaddr_in *)ss;
        s4->sin_family = AF_INET;
        s4->sin_port = htons((uint16_t)addr_port);
        if (inet_pton(AF_INET, hbuf, &s4->sin_addr) != 1) {
            errno = EINVAL;
            return -1;
        }
        *slen_out = (socklen_t)sizeof(*s4);
        return 1;
    }
    if (addr_fam == AF_INET6 && addr_bytes != NULL && addr_len > 0) {
        char hbuf[INET6_ADDRSTRLEN + 1];
        if (addr_len >= sizeof(hbuf)) { errno = EINVAL; return -1; }
        memcpy(hbuf, addr_bytes, addr_len);
        hbuf[addr_len] = '\0';
        struct sockaddr_in6 *s6 = (struct sockaddr_in6 *)ss;
        s6->sin6_family = AF_INET6;
        s6->sin6_port = htons((uint16_t)addr_port);
        s6->sin6_scope_id = addr_scope;
        if (inet_pton(AF_INET6, hbuf, &s6->sin6_addr) != 1) {
            errno = EINVAL;
            return -1;
        }
        *slen_out = (socklen_t)sizeof(*s6);
        return 1;
    }
    if (addr_fam == AF_UNIX && addr_bytes != NULL && addr_len > 0) {
        struct sockaddr_un *su = (struct sockaddr_un *)ss;
        su->sun_family = AF_UNIX;
        if (addr_len > sizeof(su->sun_path)) { errno = EINVAL; return -1; }
        memcpy(su->sun_path, addr_bytes, addr_len);
        if (addr_bytes[0] != 0 && addr_len < sizeof(su->sun_path)) {
            su->sun_path[addr_len] = '\0';
            *slen_out = (socklen_t)(offsetof(struct sockaddr_un, sun_path)
                + addr_len + 1u);
        } else {
            *slen_out = (socklen_t)(offsetof(struct sockaddr_un, sun_path)
                + addr_len);
        }
        return 1;
    }
    return 0;
}

int64_t bp_sendmsg(int32_t fd, const uint8_t *data, size_t dlen,
    const int32_t *anc_hdr, size_t ah_len,
    const uint8_t *anc_data, size_t ad_len, int32_t flags,
    int32_t addr_fam, const uint8_t *addr_bytes, size_t addr_len,
    int32_t addr_port, uint32_t addr_scope) {
    struct msghdr msg;
    memset(&msg, 0, sizeof(msg));
    struct sockaddr_storage ss;
    socklen_t slen = 0;
    int has_addr = bp_build_sockaddr(addr_fam, addr_bytes, addr_len,
        addr_port, addr_scope, &ss, &slen);
    if (has_addr < 0) { return -1; }
    if (has_addr > 0) {
        msg.msg_name = &ss;
        msg.msg_namelen = slen;
    }
    struct iovec iov;
    iov.iov_base = (void *)(uintptr_t)data;
    iov.iov_len = dlen;
    if (dlen > 0) {
        msg.msg_iov = &iov;
        msg.msg_iovlen = 1;
    }
    uint8_t *cbuf = NULL;
    size_t n_anc = ah_len / 3;
    if (n_anc > 0 && anc_hdr != NULL) {
        size_t total_c = 0;
        for (size_t i = 0; i < n_anc; i++) {
            int32_t clen = anc_hdr[i * 3 + 2];
            if (clen < 0) { errno = EINVAL; return -1; }
            total_c += CMSG_SPACE((size_t)clen);
        }
        cbuf = (uint8_t *)calloc(1, total_c);
        if (cbuf == NULL) { errno = ENOMEM; return -1; }
        msg.msg_control = cbuf;
        msg.msg_controllen = total_c;
        struct cmsghdr *cm = CMSG_FIRSTHDR(&msg);
        size_t doff = 0;
        for (size_t i = 0; i < n_anc && cm != NULL; i++) {
            int32_t lvl = anc_hdr[i * 3 + 0];
            int32_t ctp = anc_hdr[i * 3 + 1];
            size_t clen = (size_t)anc_hdr[i * 3 + 2];
            if (doff + clen > ad_len) {
                free(cbuf);
                errno = EINVAL;
                return -1;
            }
            cm->cmsg_level = (int)lvl;
            cm->cmsg_type = (int)ctp;
            cm->cmsg_len = CMSG_LEN(clen);
            if (clen > 0) {
                memcpy(CMSG_DATA(cm), anc_data + doff, clen);
            }
            doff += clen;
            cm = CMSG_NXTHDR(&msg, cm);
        }
        msg.msg_controllen = total_c;
    }
    ssize_t rc = sendmsg((int)fd, &msg, (int)flags);
    int saved = errno;
    free(cbuf);
    if (rc < 0) { errno = saved; return -1; }
    return (int64_t)rc;
}

static int32_t bp_sockaddr_to_out(const struct sockaddr_storage *ss,
    socklen_t slen, uint8_t *addr_buf, size_t cap,
    int32_t *meta4, size_t mcap) {
    if (meta4 != NULL && mcap >= 4) {
        meta4[0] = (int32_t)ss->ss_family;
        meta4[1] = 0;
        meta4[2] = 0;
        meta4[3] = 0;
    }
    if (ss->ss_family == AF_INET && slen >= (socklen_t)sizeof(struct sockaddr_in)) {
        const struct sockaddr_in *s4 = (const struct sockaddr_in *)ss;
        char txt[INET_ADDRSTRLEN];
        if (inet_ntop(AF_INET, &s4->sin_addr, txt, sizeof(txt)) == NULL) {
            return -1;
        }
        size_t n = strlen(txt);
        if (n > cap) { n = cap; }
        if (addr_buf != NULL && n > 0) { memcpy(addr_buf, txt, n); }
        if (meta4 != NULL && mcap >= 4) {
            meta4[1] = (int32_t)ntohs(s4->sin_port);
        }
        return (int32_t)n;
    }
    if (ss->ss_family == AF_INET6 && slen >= (socklen_t)sizeof(struct sockaddr_in6)) {
        const struct sockaddr_in6 *s6 = (const struct sockaddr_in6 *)ss;
        char txt[INET6_ADDRSTRLEN];
        if (inet_ntop(AF_INET6, &s6->sin6_addr, txt, sizeof(txt)) == NULL) {
            return -1;
        }
        size_t n = strlen(txt);
        if (n > cap) { n = cap; }
        if (addr_buf != NULL && n > 0) { memcpy(addr_buf, txt, n); }
        if (meta4 != NULL && mcap >= 4) {
            meta4[1] = (int32_t)ntohs(s6->sin6_port);
            meta4[2] = (int32_t)ntohl(s6->sin6_flowinfo);
            meta4[3] = (int32_t)s6->sin6_scope_id;
        }
        return (int32_t)n;
    }
    if (ss->ss_family == AF_UNIX) {
        const struct sockaddr_un *su = (const struct sockaddr_un *)ss;
        size_t hdr = offsetof(struct sockaddr_un, sun_path);
        size_t n = 0;
        if ((size_t)slen > hdr) {
            size_t avail = (size_t)slen - hdr;
            if (su->sun_path[0] == '\0') {
                n = avail;
            } else {
                n = strnlen(su->sun_path, avail);
            }
        }
        if (n > cap) { n = cap; }
        if (addr_buf != NULL && n > 0) { memcpy(addr_buf, su->sun_path, n); }
        return (int32_t)n;
    }
    if (meta4 != NULL && mcap >= 4) { meta4[0] = 0; }
    return 0;
}

int64_t bp_recvmsg(int32_t fd, uint8_t *data, size_t dlen,
    int32_t ancbufsize, int32_t flags,
    int32_t *out_flags, size_t of_cap,
    int32_t *anc_hdr_out, size_t ah_cap,
    uint8_t *anc_data_out, size_t ad_cap,
    int32_t *out_counts3, size_t oc_cap,
    uint8_t *addr_buf, size_t addr_cap,
    int32_t *addr_meta4, size_t am_cap) {
    struct msghdr msg;
    memset(&msg, 0, sizeof(msg));
    struct sockaddr_storage ss;
    memset(&ss, 0, sizeof(ss));
    msg.msg_name = &ss;
    msg.msg_namelen = (socklen_t)sizeof(ss);
    struct iovec iov;
    iov.iov_base = data;
    iov.iov_len = dlen;
    if (dlen > 0) {
        msg.msg_iov = &iov;
        msg.msg_iovlen = 1;
    }
    uint8_t *cbuf = NULL;
    if (ancbufsize > 0) {
        cbuf = (uint8_t *)calloc(1, (size_t)ancbufsize);
        if (cbuf == NULL) { errno = ENOMEM; return -1; }
        msg.msg_control = cbuf;
        msg.msg_controllen = (size_t)ancbufsize;
    }
    ssize_t rc = recvmsg((int)fd, &msg, (int)flags);
    int saved = errno;
    if (rc < 0) {
        free(cbuf);
        errno = saved;
        return -1;
    }
    if (out_flags != NULL && of_cap >= 1) {
        out_flags[0] = (int32_t)msg.msg_flags;
    }
    int32_t n_anc = 0;
    size_t ad_pos = 0;
    if (cbuf != NULL && msg.msg_controllen > 0) {
        const uint8_t *cend = cbuf + msg.msg_controllen;
        for (struct cmsghdr *cm = CMSG_FIRSTHDR(&msg); cm != NULL;
             cm = CMSG_NXTHDR(&msg, cm)) {
            if (cm->cmsg_len < CMSG_LEN(0)) { break; }
            const uint8_t *cdata = (const uint8_t *)CMSG_DATA(cm);
            if (cdata > cend) { break; }
            size_t clen = (size_t)(cm->cmsg_len - CMSG_LEN(0));
            size_t avail = (size_t)(cend - cdata);
            if (clen > avail) { clen = avail; }
            if ((size_t)(n_anc * 3 + 3) <= ah_cap && ad_pos + clen <= ad_cap) {
                anc_hdr_out[n_anc * 3 + 0] = (int32_t)cm->cmsg_level;
                anc_hdr_out[n_anc * 3 + 1] = (int32_t)cm->cmsg_type;
                anc_hdr_out[n_anc * 3 + 2] = (int32_t)clen;
                if (clen > 0) {
                    memcpy(anc_data_out + ad_pos, cdata, clen);
                }
                ad_pos += clen;
                n_anc++;
            } else if (cm->cmsg_level == SOL_SOCKET
                       && cm->cmsg_type == SCM_RIGHTS) {
                /* Never leak kernel-installed fds if caller buffer overflows. */
                for (size_t off = 0; off + sizeof(int) <= clen;
                     off += sizeof(int)) {
                    int leaked_fd = -1;
                    memcpy(&leaked_fd, cdata + off, sizeof(int));
                    if (leaked_fd >= 0) { (void)close(leaked_fd); }
                }
            }
        }
    }
    int32_t alen = 0;
    if (addr_meta4 != NULL && am_cap >= 4) {
        addr_meta4[0] = 0; addr_meta4[1] = 0; addr_meta4[2] = 0; addr_meta4[3] = 0;
    }
    if (msg.msg_namelen > 0) {
        int32_t n = bp_sockaddr_to_out(&ss, msg.msg_namelen, addr_buf, addr_cap,
            addr_meta4, am_cap);
        if (n > 0) { alen = n; }
    }
    if (out_counts3 != NULL && oc_cap >= 3) {
        out_counts3[0] = n_anc;
        out_counts3[1] = (int32_t)ad_pos;
        out_counts3[2] = alen;
    }
    free(cbuf);
    return (int64_t)rc;
}

/* ---- _posixshmem & _multiprocessing POSIX semaphores ------------------ */

int32_t bp_shm_open(const uint8_t *path, size_t plen, int32_t flags,
    uint32_t mode) {
    char sb[512];
    char *cp = bp_dup_cpath(path, plen, sb, sizeof(sb));
    if (cp == NULL) { return -1; }
    int fd = shm_open(cp, (int)flags, (mode_t)mode);
    int saved = errno;
    if (cp != sb) { free(cp); }
    if (fd < 0) { errno = saved; return -1; }
    return (int32_t)fd;
}

int32_t bp_shm_unlink(const uint8_t *path, size_t plen) {
    char sb[512];
    char *cp = bp_dup_cpath(path, plen, sb, sizeof(sb));
    if (cp == NULL) { return -1; }
    int rc = shm_unlink(cp);
    int saved = errno;
    if (cp != sb) { free(cp); }
    if (rc != 0) { errno = saved; return -1; }
    return 0;
}

int32_t bp_sem_open_create(const uint8_t *name, size_t nlen, uint32_t initval,
    uint64_t *out1, size_t cap) {
    char sb[512];
    char *cn = bp_dup_cpath(name, nlen, sb, sizeof(sb));
    if (cn == NULL) { return -1; }
    sem_t *s = sem_open(cn, O_CREAT | O_EXCL, (mode_t)0600,
        (unsigned int)initval);
    int saved = errno;
    if (cn != sb) { free(cn); }
    if (s == SEM_FAILED) { errno = saved; return -1; }
    if (out1 != NULL && cap >= 1) { out1[0] = (uint64_t)(uintptr_t)s; }
    return 0;
}

int32_t bp_sem_open_existing(const uint8_t *name, size_t nlen,
    uint64_t *out1, size_t cap) {
    char sb[512];
    char *cn = bp_dup_cpath(name, nlen, sb, sizeof(sb));
    if (cn == NULL) { return -1; }
    sem_t *s = sem_open(cn, 0);
    int saved = errno;
    if (cn != sb) { free(cn); }
    if (s == SEM_FAILED) { errno = saved; return -1; }
    if (out1 != NULL && cap >= 1) { out1[0] = (uint64_t)(uintptr_t)s; }
    return 0;
}

int32_t bp_sem_unlink(const uint8_t *name, size_t nlen) {
    char sb[512];
    char *cn = bp_dup_cpath(name, nlen, sb, sizeof(sb));
    if (cn == NULL) { return -1; }
    int rc = sem_unlink(cn);
    int saved = errno;
    if (cn != sb) { free(cn); }
    if (rc != 0) { errno = saved; return -1; }
    return 0;
}

void bp_sem_close(uint64_t handle) {
    if (handle != 0) {
        (void)sem_close((sem_t *)(uintptr_t)handle);
    }
}

int32_t bp_sem_wait(uint64_t handle) {
    if (handle == 0) { errno = EINVAL; return -1; }
    return sem_wait((sem_t *)(uintptr_t)handle) == 0 ? 0 : -1;
}

int32_t bp_sem_trywait(uint64_t handle) {
    if (handle == 0) { errno = EINVAL; return -1; }
    return sem_trywait((sem_t *)(uintptr_t)handle) == 0 ? 0 : -1;
}

int32_t bp_sem_timedwait(uint64_t handle, int64_t timeout_ns) {
    if (handle == 0) { errno = EINVAL; return -1; }
    struct timespec ts;
    if (clock_gettime(CLOCK_REALTIME, &ts) != 0) { return -1; }
    if (timeout_ns > 0) {
        int64_t add_s = timeout_ns / 1000000000LL;
        int64_t add_ns = timeout_ns % 1000000000LL;
        ts.tv_sec += (time_t)add_s;
        ts.tv_nsec += (long)add_ns;
        if (ts.tv_nsec >= 1000000000L) {
            ts.tv_sec += 1;
            ts.tv_nsec -= 1000000000L;
        }
    }
    return sem_timedwait((sem_t *)(uintptr_t)handle, &ts) == 0 ? 0 : -1;
}

int32_t bp_sem_post(uint64_t handle) {
    if (handle == 0) { errno = EINVAL; return -1; }
    return sem_post((sem_t *)(uintptr_t)handle) == 0 ? 0 : -1;
}

int32_t bp_sem_getvalue(uint64_t handle, int32_t *out1, size_t cap) {
    if (handle == 0) { errno = EINVAL; return -1; }
    int v = 0;
    if (sem_getvalue((sem_t *)(uintptr_t)handle, &v) != 0) { return -1; }
    if (out1 != NULL && cap >= 1) { out1[0] = (int32_t)v; }
    return 0;
}

/* ---- sysconf ---------------------------------------------------------- */

typedef struct { const char *name; int32_t val; } bp_sc_entry_t;
static const bp_sc_entry_t g_sysconf_names[] = {
    {"SC_ARG_MAX", _SC_ARG_MAX},
    {"SC_CHILD_MAX", _SC_CHILD_MAX},
    {"SC_CLK_TCK", _SC_CLK_TCK},
    {"SC_NGROUPS_MAX", _SC_NGROUPS_MAX},
    {"SC_OPEN_MAX", _SC_OPEN_MAX},
    {"SC_STREAM_MAX", _SC_STREAM_MAX},
    {"SC_TZNAME_MAX", _SC_TZNAME_MAX},
    {"SC_PAGESIZE", _SC_PAGESIZE},
    {"SC_PAGE_SIZE", _SC_PAGE_SIZE},
    {"SC_IOV_MAX", _SC_IOV_MAX},
    {"SC_LINE_MAX", _SC_LINE_MAX},
    {"SC_HOST_NAME_MAX", _SC_HOST_NAME_MAX},
    {"SC_LOGIN_NAME_MAX", _SC_LOGIN_NAME_MAX},
    {"SC_TTY_NAME_MAX", _SC_TTY_NAME_MAX},
    {"SC_SYMLOOP_MAX", _SC_SYMLOOP_MAX},
    {"SC_GETPW_R_SIZE_MAX", _SC_GETPW_R_SIZE_MAX},
    {"SC_GETGR_R_SIZE_MAX", _SC_GETGR_R_SIZE_MAX},
    {"SC_THREAD_STACK_MIN", _SC_THREAD_STACK_MIN},
    {"SC_NPROCESSORS_CONF", _SC_NPROCESSORS_CONF},
    {"SC_NPROCESSORS_ONLN", _SC_NPROCESSORS_ONLN},
    {"SC_PHYS_PAGES", _SC_PHYS_PAGES},
    {"SC_AVPHYS_PAGES", _SC_AVPHYS_PAGES},
    {"SC_SEM_VALUE_MAX", _SC_SEM_VALUE_MAX},
    {"SC_VERSION", _SC_VERSION},
    {"SC_JOB_CONTROL", _SC_JOB_CONTROL},
    {"SC_SAVED_IDS", _SC_SAVED_IDS},
};

int32_t bp_sysconf_count(void) {
    return (int32_t)(sizeof(g_sysconf_names) / sizeof(g_sysconf_names[0]));
}

int32_t bp_sysconf_get(int32_t idx, uint8_t *nbuf, size_t ncap,
    int32_t *vout, size_t vcap) {
    int32_t n = bp_sysconf_count();
    if (idx < 0 || idx >= n) { return -1; }
    const char *nm = g_sysconf_names[idx].name;
    size_t len = strlen(nm);
    if (len > ncap) { len = ncap; }
    if (nbuf != NULL && len > 0) { memcpy(nbuf, nm, len); }
    if (vout != NULL && vcap >= 1) { vout[0] = g_sysconf_names[idx].val; }
    return (int32_t)len;
}

int32_t bp_sysconf(int32_t name, int64_t *out1, size_t cap) {
    errno = 0;
    long v = sysconf((int)name);
    if (v == -1 && errno != 0) { return -1; }
    if (out1 != NULL && cap >= 1) { out1[0] = (int64_t)v; }
    return 0;
}

/* ---- OS mmap(2) backing for Python `mmap.mmap` ------------------------- */

int32_t bp_os_mmap(uint64_t length, int32_t prot, int32_t flags, int32_t fd,
    int64_t offset, uint64_t *addr_out, size_t cap) {
    int eff_flags = (int)flags;
    if (fd < 0) {
        eff_flags |= MAP_ANONYMOUS;
    }
    void *p = mmap(NULL, (size_t)length, (int)prot, eff_flags, (int)fd,
        (off_t)offset);
    if (p == MAP_FAILED) { return -1; }
    if (addr_out != NULL && cap >= 1) {
        addr_out[0] = (uint64_t)(uintptr_t)p;
    }
    return 0;
}

int32_t bp_os_munmap(uint64_t addr, uint64_t length) {
    if (addr == 0 || length == 0) { return 0; }
    return (munmap((void *)(uintptr_t)addr, (size_t)length) < 0) ? -1 : 0;
}

int32_t bp_os_mremap(uint64_t addr, uint64_t old_len, uint64_t new_len,
    uint64_t *addr_out, size_t cap) {
    void *p = mremap((void *)(uintptr_t)addr, (size_t)old_len, (size_t)new_len,
        MREMAP_MAYMOVE);
    if (p == MAP_FAILED) { return -1; }
    if (addr_out != NULL && cap >= 1) {
        addr_out[0] = (uint64_t)(uintptr_t)p;
    }
    return 0;
}

int32_t bp_os_msync(uint64_t addr, uint64_t off, uint64_t length) {
    uint8_t *p = (uint8_t *)(uintptr_t)addr + (size_t)off;
    return (msync((void *)p, (size_t)length, MS_SYNC) < 0) ? -1 : 0;
}

int32_t bp_os_madvise(uint64_t addr, uint64_t off, uint64_t length,
    int32_t advice) {
    uint8_t *p = (uint8_t *)(uintptr_t)addr + (size_t)off;
    return (madvise((void *)p, (size_t)length, (int)advice) < 0) ? -1 : 0;
}

uint8_t bp_mmap_get_byte(uint64_t addr, uint64_t idx) {
    const uint8_t *p = (const uint8_t *)(uintptr_t)addr;
    return p[idx];
}

void bp_mmap_set_byte(uint64_t addr, uint64_t idx, uint8_t val) {
    uint8_t *p = (uint8_t *)(uintptr_t)addr;
    p[idx] = val;
}

uint64_t bp_raw_ld_u64(uint64_t addr) {
    uint64_t v = 0;
    memcpy(&v, (const void *)(uintptr_t)addr, sizeof(v));
    return v;
}

void bp_raw_st_u64(uint64_t addr, uint64_t val) {
    memcpy((void *)(uintptr_t)addr, &val, sizeof(val));
}

void bp_mmap_read(uint64_t addr, uint64_t off, uint8_t *dst, size_t len) {
    if (len == 0 || dst == NULL) { return; }
    const uint8_t *src = (const uint8_t *)(uintptr_t)addr + (size_t)off;
    memcpy(dst, src, len);
}

void bp_mmap_write(uint64_t addr, uint64_t off, const uint8_t *src,
    size_t len) {
    if (len == 0 || src == NULL) { return; }
    uint8_t *dst = (uint8_t *)(uintptr_t)addr + (size_t)off;
    memcpy(dst, src, len);
}

void bp_mmap_move(uint64_t addr, uint64_t dest, uint64_t src, uint64_t cnt) {
    if (cnt == 0) { return; }
    uint8_t *base = (uint8_t *)(uintptr_t)addr;
    memmove(base + (size_t)dest, base + (size_t)src, (size_t)cnt);
}

uint64_t bp_mmap_readline_end(uint64_t addr, uint64_t pos, uint64_t total) {
    if (pos >= total) { return pos; }
    const uint8_t *base = (const uint8_t *)(uintptr_t)addr;
    const void *nl = memchr(base + (size_t)pos, '\n', (size_t)(total - pos));
    if (nl == NULL) { return total; }
    return (uint64_t)((const uint8_t *)nl - base) + 1u;
}

int64_t bp_mmap_find(uint64_t addr, uint64_t start, uint64_t stop,
    const uint8_t *needle, size_t nlen, int32_t rev) {
    if (nlen == 0) { return (int64_t)(rev ? stop : start); }
    if (start > stop || nlen > (size_t)(stop - start)) { return -1; }
    const uint8_t *base = (const uint8_t *)(uintptr_t)addr;
    uint8_t first = needle[0];
    if (!rev) {
        size_t cur = (size_t)start;
        size_t lim = (size_t)stop - nlen;
        while (cur <= lim) {
            const uint8_t *hit = (const uint8_t *)memchr(base + cur,
                (int)first, lim - cur + 1u);
            if (hit == NULL) { return -1; }
            size_t idx = (size_t)(hit - base);
            if (nlen == 1 || memcmp(hit + 1, needle + 1, nlen - 1u) == 0) {
                return (int64_t)idx;
            }
            cur = idx + 1u;
        }
        return -1;
    } else {
        size_t idx = (size_t)stop - nlen;
        for (;;) {
            if (base[idx] == first
                && (nlen == 1
                    || memcmp(base + idx + 1u, needle + 1, nlen - 1u) == 0)) {
                return (int64_t)idx;
            }
            if (idx == (size_t)start) { break; }
            idx--;
        }
        return -1;
    }
}

/* ---- Real POSIX getpeername(2) / getsockname(2) ----------------------- */

int32_t bp_sock_getpeername(int32_t fd, uint8_t *addr_buf, size_t cap,
    int32_t *meta4, size_t mcap) {
    struct sockaddr_storage ss;
    socklen_t slen = sizeof(ss);
    memset(&ss, 0, sizeof(ss));
    if (getpeername((int)fd, (struct sockaddr *)&ss, &slen) < 0) {
        return -1;
    }
    return bp_sockaddr_to_out(&ss, slen, addr_buf, cap, meta4, mcap);
}

int32_t bp_sock_getsockname(int32_t fd, uint8_t *addr_buf, size_t cap,
    int32_t *meta4, size_t mcap) {
    struct sockaddr_storage ss;
    socklen_t slen = sizeof(ss);
    memset(&ss, 0, sizeof(ss));
    if (getsockname((int)fd, (struct sockaddr *)&ss, &slen) < 0) {
        return -1;
    }
    return bp_sockaddr_to_out(&ss, slen, addr_buf, cap, meta4, mcap);
}

/* ---- Real POSIX in-place IP connect(2) preserving bound fd & sockopts -- */

int32_t bp_sock_connect_ip(int32_t fd, int32_t family, const uint8_t *host,
    size_t hlen, int32_t port, uint32_t scope_id, int32_t timeout_ms) {
    struct sockaddr_storage ss;
    socklen_t slen = 0;
    memset(&ss, 0, sizeof(ss));
    char hbuf[INET6_ADDRSTRLEN + 1];
    if (host == NULL || hlen == 0 || hlen >= sizeof(hbuf)) {
        errno = EINVAL;
        return -1;
    }
    memcpy(hbuf, host, hlen);
    hbuf[hlen] = '\0';
    if (family == AF_INET) {
        struct sockaddr_in *s4 = (struct sockaddr_in *)&ss;
        s4->sin_family = AF_INET;
        s4->sin_port = htons((uint16_t)port);
        if (inet_pton(AF_INET, hbuf, &s4->sin_addr) != 1) {
            errno = EINVAL;
            return -1;
        }
        slen = (socklen_t)sizeof(*s4);
    } else if (family == AF_INET6) {
        struct sockaddr_in6 *s6 = (struct sockaddr_in6 *)&ss;
        s6->sin6_family = AF_INET6;
        s6->sin6_port = htons((uint16_t)port);
        s6->sin6_scope_id = scope_id;
        if (inet_pton(AF_INET6, hbuf, &s6->sin6_addr) != 1) {
            errno = EINVAL;
            return -1;
        }
        slen = (socklen_t)sizeof(*s6);
    } else {
        errno = EAFNOSUPPORT;
        return -1;
    }

    if (timeout_ms == 0) {
        int fl = fcntl((int)fd, F_GETFL, 0);
        if (fl >= 0 && !(fl & O_NONBLOCK)) {
            (void)fcntl((int)fd, F_SETFL, fl | O_NONBLOCK);
        }
        if (connect((int)fd, (const struct sockaddr *)&ss, slen) == 0) {
            return 0;
        }
        if (errno == EINPROGRESS) {
            return 115;
        }
        return -1;
    }

    if (timeout_ms < 0) {
        int rc = connect((int)fd, (const struct sockaddr *)&ss, slen);
        if (rc == 0) { return 0; }
        if (errno == EINPROGRESS || errno == EALREADY) {
            struct pollfd pfd;
            pfd.fd = (int)fd;
            pfd.events = POLLOUT;
            pfd.revents = 0;
            int pr = poll(&pfd, 1, -1);
            if (pr < 0) { return -1; }
            int so_err = 0;
            socklen_t elen = (socklen_t)sizeof(so_err);
            if (getsockopt((int)fd, SOL_SOCKET, SO_ERROR, &so_err, &elen) < 0) {
                return -1;
            }
            if (so_err != 0) { errno = so_err; return -1; }
            return 0;
        }
        return -1;
    }

    int orig_fl = fcntl((int)fd, F_GETFL, 0);
    int changed_fl = 0;
    if (orig_fl >= 0 && !(orig_fl & O_NONBLOCK)) {
        if (fcntl((int)fd, F_SETFL, orig_fl | O_NONBLOCK) == 0) {
            changed_fl = 1;
        }
    }
    int rc = connect((int)fd, (const struct sockaddr *)&ss, slen);
    if (rc == 0) {
        if (changed_fl) { (void)fcntl((int)fd, F_SETFL, orig_fl); }
        return 0;
    }
    if (errno == EINPROGRESS || errno == EALREADY) {
        struct pollfd pfd;
        pfd.fd = (int)fd;
        pfd.events = POLLOUT;
        pfd.revents = 0;
        int pr = poll(&pfd, 1, (int)timeout_ms);
        if (pr == 0) {
            if (changed_fl) { (void)fcntl((int)fd, F_SETFL, orig_fl); }
            errno = ETIMEDOUT;
            return -1;
        }
        if (pr < 0) {
            int saved = errno;
            if (changed_fl) { (void)fcntl((int)fd, F_SETFL, orig_fl); }
            errno = saved;
            return -1;
        }
        int so_err = 0;
        socklen_t elen = (socklen_t)sizeof(so_err);
        if (getsockopt((int)fd, SOL_SOCKET, SO_ERROR, &so_err, &elen) < 0) {
            int saved = errno;
            if (changed_fl) { (void)fcntl((int)fd, F_SETFL, orig_fl); }
            errno = saved;
            return -1;
        }
        if (changed_fl) { (void)fcntl((int)fd, F_SETFL, orig_fl); }
        if (so_err != 0) {
            errno = so_err;
            return -1;
        }
        return 0;
    }
    {
        int saved = errno;
        if (changed_fl) { (void)fcntl((int)fd, F_SETFL, orig_fl); }
        errno = saved;
        return -1;
    }
}

int32_t bp_sock_setsockopt_int(int32_t fd, int32_t level, int32_t optname,
    int32_t val) {
    int v = (int)val;
    return setsockopt((int)fd, (int)level, (int)optname, &v,
        (socklen_t)sizeof(v)) == 0 ? 0 : -1;
}

int32_t bp_sock_setsockopt_bytes(int32_t fd, int32_t level, int32_t optname,
    const uint8_t *data, size_t dlen) {
    return setsockopt((int)fd, (int)level, (int)optname, data,
        (socklen_t)dlen) == 0 ? 0 : -1;
}

int32_t bp_sock_setsockopt_null(int32_t fd, int32_t level, int32_t optname,
    uint32_t optlen) {
    return setsockopt((int)fd, (int)level, (int)optname, NULL,
        (socklen_t)optlen) == 0 ? 0 : -1;
}

int32_t bp_sock_getsockopt_int(int32_t fd, int32_t level, int32_t optname,
    int32_t *out1, size_t cap) {
    int v = 0;
    socklen_t len = (socklen_t)sizeof(v);
    if (getsockopt((int)fd, (int)level, (int)optname, &v, &len) < 0) {
        return -1;
    }
    if (out1 != NULL && cap >= 1) { out1[0] = (int32_t)v; }
    return 0;
}

int32_t bp_sock_getsockopt_bytes(int32_t fd, int32_t level, int32_t optname,
    uint8_t *buf, size_t blen) {
    socklen_t len = (socklen_t)blen;
    if (getsockopt((int)fd, (int)level, (int)optname, buf, &len) < 0) {
        return -1;
    }
    return (int32_t)((size_t)len <= blen ? len : blen);
}

int64_t bp_sock_send(int32_t fd, const uint8_t *buf, size_t len,
    int32_t flags) {
    ssize_t rc = send((int)fd, buf, len, (int)flags);
    return (rc < 0) ? -1 : (int64_t)rc;
}

int64_t bp_sock_recv(int32_t fd, uint8_t *buf, size_t len, int32_t flags) {
    ssize_t rc = recv((int)fd, buf, len, (int)flags);
    return (rc < 0) ? -1 : (int64_t)rc;
}

int64_t bp_sock_sendto(int32_t fd, const uint8_t *buf, size_t len,
    int32_t flags, int32_t addr_fam, const uint8_t *addr_bytes,
    size_t addr_len, int32_t addr_port, uint32_t addr_scope) {
    struct sockaddr_storage ss;
    socklen_t slen = 0;
    int has_addr = bp_build_sockaddr(addr_fam, addr_bytes, addr_len,
        addr_port, addr_scope, &ss, &slen);
    if (has_addr <= 0) {
        if (has_addr == 0) { errno = EINVAL; }
        return -1;
    }
    ssize_t rc = sendto((int)fd, buf, len, (int)flags,
        (const struct sockaddr *)&ss, slen);
    return (rc < 0) ? -1 : (int64_t)rc;
}

int64_t bp_sock_recvfrom(int32_t fd, uint8_t *buf, size_t len, int32_t flags,
    uint8_t *addr_buf, size_t addr_cap, int32_t *meta4, size_t mcap,
    int32_t *alen_out, size_t acap) {
    struct sockaddr_storage ss;
    socklen_t slen = (socklen_t)sizeof(ss);
    memset(&ss, 0, sizeof(ss));
    ssize_t rc = recvfrom((int)fd, buf, len, (int)flags,
        (struct sockaddr *)&ss, &slen);
    if (rc < 0) { return -1; }
    int32_t an = 0;
    if (slen > 0) {
        an = bp_sockaddr_to_out(&ss, slen, addr_buf, addr_cap, meta4, mcap);
    } else if (meta4 != NULL && mcap >= 4) {
        meta4[0] = 0; meta4[1] = 0; meta4[2] = 0; meta4[3] = 0;
    }
    if (alen_out != NULL && acap >= 1) { alen_out[0] = an; }
    return (int64_t)rc;
}

/* ---- select.select(), select.poll() & select.epoll() ------------------ */

int32_t bp_select_fds(const int32_t *fds, size_t n_fds,
    const uint8_t *want_masks, size_t n_want,
    uint8_t *got_masks, size_t n_got, int64_t timeout_us) {
    size_t n = n_fds;
    if (n_want < n) { n = n_want; }
    if (n_got < n) { n = n_got; }
    fd_set rset, wset, xset;
    FD_ZERO(&rset);
    FD_ZERO(&wset);
    FD_ZERO(&xset);
    int maxfd = -1;
    for (size_t i = 0; i < n; i++) {
        int fd = (int)fds[i];
        if (fd < 0 || fd >= FD_SETSIZE) {
            errno = ERANGE;
            return -1;
        }
        uint8_t m = want_masks[i];
        if (m & 1U) { FD_SET(fd, &rset); }
        if (m & 2U) { FD_SET(fd, &wset); }
        if (m & 4U) { FD_SET(fd, &xset); }
        if (fd > maxfd) { maxfd = fd; }
        got_masks[i] = 0;
    }
    struct timeval tv;
    struct timeval *tvp = NULL;
    if (timeout_us >= 0) {
        tv.tv_sec = (time_t)(timeout_us / 1000000LL);
        tv.tv_usec = (suseconds_t)(timeout_us % 1000000LL);
        tvp = &tv;
    }
    int rc = select(maxfd + 1, &rset, &wset, &xset, tvp);
    if (rc < 0) { return -1; }
    if (rc > 0) {
        for (size_t i = 0; i < n; i++) {
            int fd = (int)fds[i];
            uint8_t m = want_masks[i];
            uint8_t g = 0;
            if ((m & 1U) && FD_ISSET(fd, &rset)) { g |= 1U; }
            if ((m & 2U) && FD_ISSET(fd, &wset)) { g |= 2U; }
            if ((m & 4U) && FD_ISSET(fd, &xset)) { g |= 4U; }
            got_masks[i] = g;
        }
    }
    return (int32_t)rc;
}

int32_t bp_poll_fds(const int32_t *fds, size_t n_fds, const int16_t *events,
    size_t n_ev, int16_t *revents, size_t n_rev, int32_t timeout_ms) {
    size_t n = n_fds;
    if (n_ev < n) { n = n_ev; }
    if (n_rev < n) { n = n_rev; }
    if (n == 0) {
        int rc = poll(NULL, 0, (int)timeout_ms);
        return (rc < 0) ? -1 : (int32_t)rc;
    }
    struct pollfd stack_pfds[64];
    struct pollfd *pfds = (n <= 64) ? stack_pfds
        : (struct pollfd *)malloc(n * sizeof(struct pollfd));
    if (!pfds) {
        errno = ENOMEM;
        return -1;
    }
    for (size_t i = 0; i < n; i++) {
        pfds[i].fd = (int)fds[i];
        pfds[i].events = (short)events[i];
        pfds[i].revents = 0;
    }
    int rc = poll(pfds, (nfds_t)n, (int)timeout_ms);
    int saved = errno;
    if (rc >= 0) {
        for (size_t i = 0; i < n; i++) {
            revents[i] = (int16_t)pfds[i].revents;
        }
    }
    if (pfds != stack_pfds) { free(pfds); }
    if (rc < 0) {
        errno = saved;
        return -1;
    }
    return (int32_t)rc;
}

int32_t bp_epoll_create1(int32_t flags) {
    int fl = (int)flags;
    if ((fl & ~EPOLL_CLOEXEC) != 0) {
        return (int32_t)epoll_create1(fl);
    }
    return (int32_t)epoll_create1(EPOLL_CLOEXEC);
}

int32_t bp_epoll_ctl(int32_t epfd, int32_t op, int32_t fd, uint32_t events) {
    struct epoll_event ev;
    memset(&ev, 0, sizeof(ev));
    ev.events = events;
    ev.data.fd = (int)fd;
    int k_op = (op == 1) ? EPOLL_CTL_ADD
        : (op == 2) ? EPOLL_CTL_DEL : EPOLL_CTL_MOD;
    return epoll_ctl((int)epfd, k_op, (int)fd, &ev) == 0 ? 0 : -1;
}

int32_t bp_epoll_wait(int32_t epfd, int32_t *out_fds, size_t fds_cap,
    uint32_t *out_events, size_t ev_cap, int32_t timeout_ms) {
    size_t cap = (fds_cap < ev_cap) ? fds_cap : ev_cap;
    if (cap == 0) {
        errno = EINVAL;
        return -1;
    }
    if (cap > (size_t)INT_MAX) { cap = (size_t)INT_MAX; }
    struct epoll_event stack_evs[64];
    struct epoll_event *evs = (cap <= 64) ? stack_evs
        : (struct epoll_event *)malloc(cap * sizeof(struct epoll_event));
    if (!evs) {
        errno = ENOMEM;
        return -1;
    }
    int rc = epoll_wait((int)epfd, evs, (int)cap, (int)timeout_ms);
    int saved = errno;
    if (rc > 0) {
        for (int i = 0; i < rc; i++) {
            out_fds[i] = (int32_t)evs[i].data.fd;
            out_events[i] = evs[i].events;
        }
    }
    if (evs != stack_evs) { free(evs); }
    if (rc < 0) {
        errno = saved;
        return -1;
    }
    return (int32_t)rc;
}
