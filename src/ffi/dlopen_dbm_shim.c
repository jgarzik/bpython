/*
 * Pure C11 dlopen shim for Python's `_gdbm` (`libgdbm`) and `_dbm`
 * (`libgdbm_compat` / POSIX ndbm) native modules.
 *
 * Uses `dlopen(..., RTLD_LAZY | RTLD_LOCAL)` at runtime so bpython has
 * zero compile-time or link-time dependency on GPL libraries.  If the
 * shared library is absent on the host, module initialization cleanly
 * raises ImportError.
 */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

/* Standard gdbm / ndbm datum ABI on 64-bit Linux (x86_64 & aarch64). */
typedef struct {
    char *dptr;
    int dsize;
} bp_datum;

/* GDBM open / store constants (stable across libgdbm 1.x). */
#define BP_GDBM_READER  0
#define BP_GDBM_WRITER  1
#define BP_GDBM_WRCREAT 2
#define BP_GDBM_NEWDB   3
#define BP_GDBM_FAST    0x0010
#define BP_GDBM_SYNC    0x0020
#define BP_GDBM_NOLOCK  0x0040
#define BP_GDBM_INSERT  0
#define BP_GDBM_REPLACE 1
#define BP_GDBM_ITEM_NOT_FOUND 15

#define BP_DBM_INSERT  0
#define BP_DBM_REPLACE 1

/* Strict C11 dlsym-to-fnptr helper (avoids -Wpedantic object->fn cast). */
#define BP_LOAD_SYM(handle, dst, sym_name) do { \
    void *_bp_s = dlsym((handle), (sym_name)); \
    if (_bp_s == NULL) { return 0; } \
    memcpy(&(dst), &_bp_s, sizeof(dst)); \
} while (0)

/* ---- One-shot detached buffer for values larger than caller buffer ---- */

typedef struct {
    uint8_t *data;
    size_t len;
} bp_dbm_buf;

static uint64_t bp_dbm_buf_make(const void *src, size_t len) {
    bp_dbm_buf *b = (bp_dbm_buf *)malloc(sizeof(bp_dbm_buf));
    if (b == NULL) { return 0; }
    b->data = (uint8_t *)malloc(len > 0 ? len : 1);
    if (b->data == NULL) {
        free(b);
        return 0;
    }
    if (len > 0 && src != NULL) { memcpy(b->data, src, len); }
    b->len = len;
    return (uint64_t)(uintptr_t)b;
}

void bp_dbm_buf_take(uint64_t bid, uint8_t *dst, size_t cap) {
    if (bid == 0) { return; }
    bp_dbm_buf *b = (bp_dbm_buf *)(uintptr_t)bid;
    size_t n = b->len < cap ? b->len : cap;
    if (dst != NULL && n > 0 && b->data != NULL) {
        memcpy(dst, b->data, n);
    }
    free(b->data);
    free(b);
}

void bp_dbm_buf_drop(uint64_t bid) {
    if (bid == 0) { return; }
    bp_dbm_buf *b = (bp_dbm_buf *)(uintptr_t)bid;
    free(b->data);
    free(b);
}

/* ---- dlopen loader for libgdbm ---------------------------------------- */

typedef void *(*fn_gdbm_open)(const char *, int, int, int, void (*)(const char *));
typedef void (*fn_gdbm_close)(void *);
typedef bp_datum (*fn_gdbm_fetch)(void *, bp_datum);
typedef int (*fn_gdbm_store)(void *, bp_datum, bp_datum, int);
typedef int (*fn_gdbm_delete)(void *, bp_datum);
typedef bp_datum (*fn_gdbm_firstkey)(void *);
typedef bp_datum (*fn_gdbm_nextkey)(void *, bp_datum);
typedef int (*fn_gdbm_exists)(void *, bp_datum);
typedef void (*fn_gdbm_sync)(void *);
typedef int (*fn_gdbm_reorganize)(void *);
typedef int *(*fn_gdbm_errno_location)(void);
typedef const char *(*fn_gdbm_strerror)(int);

static pthread_mutex_t g_gdbm_load_mu = PTHREAD_MUTEX_INITIALIZER;
static int g_gdbm_state = 0; /* 0=unloaded, 1=ok, -1=failed */
static void *g_gdbm_so = NULL;
static fn_gdbm_open p_gdbm_open = NULL;
static fn_gdbm_close p_gdbm_close = NULL;
static fn_gdbm_fetch p_gdbm_fetch = NULL;
static fn_gdbm_store p_gdbm_store = NULL;
static fn_gdbm_delete p_gdbm_delete = NULL;
static fn_gdbm_firstkey p_gdbm_firstkey = NULL;
static fn_gdbm_nextkey p_gdbm_nextkey = NULL;
static fn_gdbm_exists p_gdbm_exists = NULL;
static fn_gdbm_sync p_gdbm_sync = NULL;
static fn_gdbm_reorganize p_gdbm_reorganize = NULL;
static fn_gdbm_errno_location p_gdbm_errno_location = NULL;
static fn_gdbm_strerror p_gdbm_strerror = NULL;
static const int *p_gdbm_version_number = NULL;

static int bp_gdbm_load_locked(void) {
    static const char *const candidates[] = {
        "libgdbm.so.6",
        "libgdbm.so",
        "libgdbm.so.5",
        "libgdbm.so.4",
    };
    void *h = NULL;
    for (size_t i = 0; i < sizeof(candidates) / sizeof(candidates[0]); i++) {
        h = dlopen(candidates[i], RTLD_LAZY | RTLD_LOCAL);
        if (h != NULL) { break; }
    }
    if (h == NULL) { return 0; }
    BP_LOAD_SYM(h, p_gdbm_open, "gdbm_open");
    BP_LOAD_SYM(h, p_gdbm_close, "gdbm_close");
    BP_LOAD_SYM(h, p_gdbm_fetch, "gdbm_fetch");
    BP_LOAD_SYM(h, p_gdbm_store, "gdbm_store");
    BP_LOAD_SYM(h, p_gdbm_delete, "gdbm_delete");
    BP_LOAD_SYM(h, p_gdbm_firstkey, "gdbm_firstkey");
    BP_LOAD_SYM(h, p_gdbm_nextkey, "gdbm_nextkey");
    BP_LOAD_SYM(h, p_gdbm_exists, "gdbm_exists");
    BP_LOAD_SYM(h, p_gdbm_sync, "gdbm_sync");
    BP_LOAD_SYM(h, p_gdbm_reorganize, "gdbm_reorganize");
    BP_LOAD_SYM(h, p_gdbm_errno_location, "gdbm_errno_location");
    BP_LOAD_SYM(h, p_gdbm_strerror, "gdbm_strerror");
    p_gdbm_version_number = (const int *)dlsym(h, "gdbm_version_number");
    g_gdbm_so = h;
    return 1;
}

int32_t bp_gdbm_init(int32_t *ver3, size_t vcap) {
    pthread_mutex_lock(&g_gdbm_load_mu);
    if (g_gdbm_state == 0) {
        g_gdbm_state = bp_gdbm_load_locked() ? 1 : -1;
    }
    int ok = (g_gdbm_state == 1);
    pthread_mutex_unlock(&g_gdbm_load_mu);
    if (!ok) { return 0; }
    if (ver3 != NULL && vcap >= 3) {
        if (p_gdbm_version_number != NULL) {
            ver3[0] = (int32_t)p_gdbm_version_number[0];
            ver3[1] = (int32_t)p_gdbm_version_number[1];
            ver3[2] = (int32_t)p_gdbm_version_number[2];
        } else {
            ver3[0] = 1;
            ver3[1] = 0;
            ver3[2] = 0;
        }
    }
    return 1;
}

static int bp_gdbm_get_errno(void) {
    if (p_gdbm_errno_location != NULL) {
        int *p = p_gdbm_errno_location();
        if (p != NULL) { return *p; }
    }
    return 0;
}

static void bp_gdbm_copy_err(int gerr, int sys_err, int32_t *err2, size_t ecap,
    uint8_t *msg_buf, size_t mcap, int32_t *mlen_out) {
    if (err2 != NULL && ecap >= 2) {
        err2[0] = (int32_t)gerr;
        err2[1] = (int32_t)sys_err;
    }
    const char *s = (gerr != 0 && p_gdbm_strerror != NULL)
        ? p_gdbm_strerror(gerr)
        : (sys_err != 0 ? strerror(sys_err) : "GDBM error");
    if (s == NULL) { s = "GDBM error"; }
    size_t n = strlen(s);
    if (n > mcap) { n = mcap; }
    if (msg_buf != NULL && n > 0) { memcpy(msg_buf, s, n); }
    if (mlen_out != NULL) { *mlen_out = (int32_t)n; }
}

typedef struct {
    void *dbf;
    pthread_mutex_t mu;
    int closed;
    int readonly;
} bp_gdbm_handle;

uint64_t bp_gdbm_open(const uint8_t *path, size_t plen, int32_t flags,
    int32_t mode, int32_t *err2, size_t ecap, uint8_t *msg_buf, size_t mcap) {
    if (g_gdbm_state != 1) {
        if (err2 != NULL && ecap >= 2) { err2[0] = -1; err2[1] = 0; }
        return 0;
    }
    char *pstr = (char *)malloc(plen + 1);
    if (pstr == NULL) {
        if (err2 != NULL && ecap >= 2) { err2[0] = 0; err2[1] = ENOMEM; }
        return 0;
    }
    if (plen > 0 && path != NULL) { memcpy(pstr, path, plen); }
    pstr[plen] = '\0';

    errno = 0;
    if (p_gdbm_errno_location != NULL) {
        int *p = p_gdbm_errno_location();
        if (p != NULL) { *p = 0; }
    }
    void *dbf = p_gdbm_open(pstr, 0, (int)flags, (int)mode, NULL);
    int saved_errno = errno;
    int gerr = bp_gdbm_get_errno();
    free(pstr);

    if (dbf == NULL) {
        int32_t mlen = 0;
        bp_gdbm_copy_err(gerr, saved_errno, err2, ecap, msg_buf, mcap, &mlen);
        if (err2 != NULL && ecap >= 3) { err2[2] = mlen; }
        return 0;
    }
    bp_gdbm_handle *h = (bp_gdbm_handle *)malloc(sizeof(bp_gdbm_handle));
    if (h == NULL) {
        p_gdbm_close(dbf);
        if (err2 != NULL && ecap >= 2) { err2[0] = 0; err2[1] = ENOMEM; }
        return 0;
    }
    h->dbf = dbf;
    pthread_mutex_init(&h->mu, NULL);
    h->closed = 0;
    h->readonly = ((flags & 7) == BP_GDBM_READER) ? 1 : 0;
    return (uint64_t)(uintptr_t)h;
}

void bp_gdbm_close(uint64_t hid) {
    if (hid == 0) { return; }
    bp_gdbm_handle *h = (bp_gdbm_handle *)(uintptr_t)hid;
    pthread_mutex_lock(&h->mu);
    if (!h->closed && h->dbf != NULL) {
        p_gdbm_close(h->dbf);
        h->dbf = NULL;
        h->closed = 1;
    }
    pthread_mutex_unlock(&h->mu);
}

void bp_gdbm_free(uint64_t hid) {
    if (hid == 0) { return; }
    bp_gdbm_handle *h = (bp_gdbm_handle *)(uintptr_t)hid;
    pthread_mutex_lock(&h->mu);
    if (!h->closed && h->dbf != NULL) {
        p_gdbm_close(h->dbf);
        h->dbf = NULL;
        h->closed = 1;
    }
    pthread_mutex_unlock(&h->mu);
    pthread_mutex_destroy(&h->mu);
    free(h);
}

int32_t bp_gdbm_is_closed(uint64_t hid) {
    if (hid == 0) { return 1; }
    bp_gdbm_handle *h = (bp_gdbm_handle *)(uintptr_t)hid;
    pthread_mutex_lock(&h->mu);
    int c = h->closed;
    pthread_mutex_unlock(&h->mu);
    return (int32_t)c;
}

/* Returns: >=0 length of value (if > cap, out_big[0] holds detached buf),
 * -1 if key not found, -2 if closed, -3 if gdbm error. */
int64_t bp_gdbm_fetch(uint64_t hid, const uint8_t *key, size_t klen,
    uint8_t *dst, size_t cap, uint64_t *out_big, size_t bcap) {
    if (out_big != NULL && bcap >= 1) { out_big[0] = 0; }
    if (hid == 0) { return -2; }
    bp_gdbm_handle *h = (bp_gdbm_handle *)(uintptr_t)hid;
    pthread_mutex_lock(&h->mu);
    if (h->closed || h->dbf == NULL) {
        pthread_mutex_unlock(&h->mu);
        return -2;
    }
    bp_datum kd;
    kd.dptr = (klen > 0) ? (char *)(uintptr_t)key : "";
    kd.dsize = (int)klen;
    bp_datum vd = p_gdbm_fetch(h->dbf, kd);
    if (vd.dptr == NULL) {
        int gerr = bp_gdbm_get_errno();
        pthread_mutex_unlock(&h->mu);
        if (gerr == 0 || gerr == BP_GDBM_ITEM_NOT_FOUND) { return -1; }
        return -3;
    }
    size_t vlen = (vd.dsize > 0) ? (size_t)vd.dsize : 0;
    if (vlen <= cap) {
        if (dst != NULL && vlen > 0) { memcpy(dst, vd.dptr, vlen); }
    } else {
        uint64_t bid = bp_dbm_buf_make(vd.dptr, vlen);
        if (bid == 0) {
            free(vd.dptr);
            pthread_mutex_unlock(&h->mu);
            return -3;
        }
        if (out_big != NULL && bcap >= 1) { out_big[0] = bid; }
    }
    free(vd.dptr);
    pthread_mutex_unlock(&h->mu);
    return (int64_t)vlen;
}

/* Returns: 0 ok, 1 exists (INSERT), -2 closed, -3 error (msg in msg_buf). */
int32_t bp_gdbm_store(uint64_t hid, const uint8_t *key, size_t klen,
    const uint8_t *val, size_t vlen, int32_t replace,
    uint8_t *msg_buf, size_t mcap, int32_t *mlen_out, size_t ocap) {
    if (mlen_out != NULL && ocap >= 1) { mlen_out[0] = 0; }
    if (hid == 0) { return -2; }
    bp_gdbm_handle *h = (bp_gdbm_handle *)(uintptr_t)hid;
    pthread_mutex_lock(&h->mu);
    if (h->closed || h->dbf == NULL) {
        pthread_mutex_unlock(&h->mu);
        return -2;
    }
    bp_datum kd;
    kd.dptr = (klen > 0) ? (char *)(uintptr_t)key : "";
    kd.dsize = (int)klen;
    bp_datum vd;
    vd.dptr = (vlen > 0) ? (char *)(uintptr_t)val : "";
    vd.dsize = (int)vlen;
    errno = 0;
    int rc = p_gdbm_store(h->dbf, kd, vd, replace ? BP_GDBM_REPLACE : BP_GDBM_INSERT);
    int gerr = bp_gdbm_get_errno();
    int serr = errno;
    pthread_mutex_unlock(&h->mu);
    if (rc < 0) {
        int32_t ml = 0;
        bp_gdbm_copy_err(gerr, serr, NULL, 0, msg_buf, mcap, &ml);
        if (mlen_out != NULL && ocap >= 1) { mlen_out[0] = ml; }
        return -3;
    }
    return (int32_t)rc;
}

/* Returns: 0 ok, -1 not found, -2 closed, -3 error (e.g. readonly). */
int32_t bp_gdbm_delete(uint64_t hid, const uint8_t *key, size_t klen,
    uint8_t *msg_buf, size_t mcap, int32_t *mlen_out, size_t ocap) {
    if (mlen_out != NULL && ocap >= 1) { mlen_out[0] = 0; }
    if (hid == 0) { return -2; }
    bp_gdbm_handle *h = (bp_gdbm_handle *)(uintptr_t)hid;
    pthread_mutex_lock(&h->mu);
    if (h->closed || h->dbf == NULL) {
        pthread_mutex_unlock(&h->mu);
        return -2;
    }
    bp_datum kd;
    kd.dptr = (klen > 0) ? (char *)(uintptr_t)key : "";
    kd.dsize = (int)klen;
    errno = 0;
    int rc = p_gdbm_delete(h->dbf, kd);
    int gerr = bp_gdbm_get_errno();
    int serr = errno;
    pthread_mutex_unlock(&h->mu);
    if (rc < 0) {
        if (gerr == BP_GDBM_ITEM_NOT_FOUND) { return -1; }
        int32_t ml = 0;
        bp_gdbm_copy_err(gerr, serr, NULL, 0, msg_buf, mcap, &ml);
        if (mlen_out != NULL && ocap >= 1) { mlen_out[0] = ml; }
        return -3;
    }
    return 0;
}

/* Returns: 1 exists, 0 not exists, -2 closed. */
int32_t bp_gdbm_exists(uint64_t hid, const uint8_t *key, size_t klen) {
    if (hid == 0) { return -2; }
    bp_gdbm_handle *h = (bp_gdbm_handle *)(uintptr_t)hid;
    pthread_mutex_lock(&h->mu);
    if (h->closed || h->dbf == NULL) {
        pthread_mutex_unlock(&h->mu);
        return -2;
    }
    bp_datum kd;
    kd.dptr = (klen > 0) ? (char *)(uintptr_t)key : "";
    kd.dsize = (int)klen;
    int ex = p_gdbm_exists(h->dbf, kd);
    pthread_mutex_unlock(&h->mu);
    return ex ? 1 : 0;
}

/* Returns: >=0 key len (if > cap, out_big[0] holds detached buf), -1 none, -2 closed. */
int64_t bp_gdbm_firstkey(uint64_t hid, uint8_t *dst, size_t cap,
    uint64_t *out_big, size_t bcap) {
    if (out_big != NULL && bcap >= 1) { out_big[0] = 0; }
    if (hid == 0) { return -2; }
    bp_gdbm_handle *h = (bp_gdbm_handle *)(uintptr_t)hid;
    pthread_mutex_lock(&h->mu);
    if (h->closed || h->dbf == NULL) {
        pthread_mutex_unlock(&h->mu);
        return -2;
    }
    bp_datum kd = p_gdbm_firstkey(h->dbf);
    if (kd.dptr == NULL) {
        pthread_mutex_unlock(&h->mu);
        return -1;
    }
    size_t klen = (kd.dsize > 0) ? (size_t)kd.dsize : 0;
    if (klen <= cap) {
        if (dst != NULL && klen > 0) { memcpy(dst, kd.dptr, klen); }
    } else {
        uint64_t bid = bp_dbm_buf_make(kd.dptr, klen);
        if (bid == 0) {
            free(kd.dptr);
            pthread_mutex_unlock(&h->mu);
            return -3;
        }
        if (out_big != NULL && bcap >= 1) { out_big[0] = bid; }
    }
    free(kd.dptr);
    pthread_mutex_unlock(&h->mu);
    return (int64_t)klen;
}

int64_t bp_gdbm_nextkey(uint64_t hid, const uint8_t *prev, size_t plen,
    uint8_t *dst, size_t cap, uint64_t *out_big, size_t bcap) {
    if (out_big != NULL && bcap >= 1) { out_big[0] = 0; }
    if (hid == 0) { return -2; }
    bp_gdbm_handle *h = (bp_gdbm_handle *)(uintptr_t)hid;
    pthread_mutex_lock(&h->mu);
    if (h->closed || h->dbf == NULL) {
        pthread_mutex_unlock(&h->mu);
        return -2;
    }
    bp_datum pk;
    pk.dptr = (plen > 0) ? (char *)(uintptr_t)prev : "";
    pk.dsize = (int)plen;
    bp_datum kd = p_gdbm_nextkey(h->dbf, pk);
    if (kd.dptr == NULL) {
        pthread_mutex_unlock(&h->mu);
        return -1;
    }
    size_t klen = (kd.dsize > 0) ? (size_t)kd.dsize : 0;
    if (klen <= cap) {
        if (dst != NULL && klen > 0) { memcpy(dst, kd.dptr, klen); }
    } else {
        uint64_t bid = bp_dbm_buf_make(kd.dptr, klen);
        if (bid == 0) {
            free(kd.dptr);
            pthread_mutex_unlock(&h->mu);
            return -3;
        }
        if (out_big != NULL && bcap >= 1) { out_big[0] = bid; }
    }
    free(kd.dptr);
    pthread_mutex_unlock(&h->mu);
    return (int64_t)klen;
}

int64_t bp_gdbm_count(uint64_t hid) {
    if (hid == 0) { return -2; }
    bp_gdbm_handle *h = (bp_gdbm_handle *)(uintptr_t)hid;
    pthread_mutex_lock(&h->mu);
    if (h->closed || h->dbf == NULL) {
        pthread_mutex_unlock(&h->mu);
        return -2;
    }
    int64_t n = 0;
    bp_datum k = p_gdbm_firstkey(h->dbf);
    while (k.dptr != NULL) {
        n++;
        bp_datum nxt = p_gdbm_nextkey(h->dbf, k);
        free(k.dptr);
        k = nxt;
    }
    pthread_mutex_unlock(&h->mu);
    return n;
}

int32_t bp_gdbm_nonempty(uint64_t hid) {
    if (hid == 0) { return -2; }
    bp_gdbm_handle *h = (bp_gdbm_handle *)(uintptr_t)hid;
    pthread_mutex_lock(&h->mu);
    if (h->closed || h->dbf == NULL) {
        pthread_mutex_unlock(&h->mu);
        return -2;
    }
    bp_datum k = p_gdbm_firstkey(h->dbf);
    int res = (k.dptr != NULL) ? 1 : 0;
    if (k.dptr != NULL) { free(k.dptr); }
    pthread_mutex_unlock(&h->mu);
    return res;
}

int32_t bp_gdbm_sync(uint64_t hid) {
    if (hid == 0) { return -2; }
    bp_gdbm_handle *h = (bp_gdbm_handle *)(uintptr_t)hid;
    pthread_mutex_lock(&h->mu);
    if (h->closed || h->dbf == NULL) {
        pthread_mutex_unlock(&h->mu);
        return -2;
    }
    p_gdbm_sync(h->dbf);
    pthread_mutex_unlock(&h->mu);
    return 0;
}

int32_t bp_gdbm_reorganize(uint64_t hid, uint8_t *msg_buf, size_t mcap,
    int32_t *mlen_out, size_t ocap) {
    if (mlen_out != NULL && ocap >= 1) { mlen_out[0] = 0; }
    if (hid == 0) { return -2; }
    bp_gdbm_handle *h = (bp_gdbm_handle *)(uintptr_t)hid;
    pthread_mutex_lock(&h->mu);
    if (h->closed || h->dbf == NULL) {
        pthread_mutex_unlock(&h->mu);
        return -2;
    }
    errno = 0;
    int rc = p_gdbm_reorganize(h->dbf);
    int gerr = bp_gdbm_get_errno();
    int serr = errno;
    pthread_mutex_unlock(&h->mu);
    if (rc < 0) {
        int32_t ml = 0;
        bp_gdbm_copy_err(gerr, serr, NULL, 0, msg_buf, mcap, &ml);
        if (mlen_out != NULL && ocap >= 1) { mlen_out[0] = ml; }
        return -3;
    }
    return 0;
}

/* ---- dlopen loader for libgdbm_compat (POSIX ndbm / `_dbm`) ----------- */

typedef void *(*fn_dbm_open)(const char *, int, int);
typedef void (*fn_dbm_close)(void *);
typedef bp_datum (*fn_dbm_fetch)(void *, bp_datum);
typedef int (*fn_dbm_store)(void *, bp_datum, bp_datum, int);
typedef int (*fn_dbm_delete)(void *, bp_datum);
typedef bp_datum (*fn_dbm_firstkey)(void *);
typedef bp_datum (*fn_dbm_nextkey)(void *);
typedef int (*fn_dbm_error)(void *);
typedef int (*fn_dbm_clearerr)(void *);

static pthread_mutex_t g_ndbm_load_mu = PTHREAD_MUTEX_INITIALIZER;
static int g_ndbm_state = 0; /* 0=unloaded, 1=ok, -1=failed */
static void *g_ndbm_so = NULL;
static fn_dbm_open p_dbm_open = NULL;
static fn_dbm_close p_dbm_close = NULL;
static fn_dbm_fetch p_dbm_fetch = NULL;
static fn_dbm_store p_dbm_store = NULL;
static fn_dbm_delete p_dbm_delete = NULL;
static fn_dbm_firstkey p_dbm_firstkey = NULL;
static fn_dbm_nextkey p_dbm_nextkey = NULL;
static fn_dbm_error p_dbm_error = NULL;
static fn_dbm_clearerr p_dbm_clearerr = NULL;

static int bp_ndbm_load_locked(void) {
    static const char *const candidates[] = {
        "libgdbm_compat.so.4",
        "libgdbm_compat.so",
        "libgdbm_compat.so.3",
    };
    void *h = NULL;
    for (size_t i = 0; i < sizeof(candidates) / sizeof(candidates[0]); i++) {
        h = dlopen(candidates[i], RTLD_LAZY | RTLD_LOCAL);
        if (h != NULL) { break; }
    }
    if (h == NULL) { return 0; }
    BP_LOAD_SYM(h, p_dbm_open, "dbm_open");
    BP_LOAD_SYM(h, p_dbm_close, "dbm_close");
    BP_LOAD_SYM(h, p_dbm_fetch, "dbm_fetch");
    BP_LOAD_SYM(h, p_dbm_store, "dbm_store");
    BP_LOAD_SYM(h, p_dbm_delete, "dbm_delete");
    BP_LOAD_SYM(h, p_dbm_firstkey, "dbm_firstkey");
    BP_LOAD_SYM(h, p_dbm_nextkey, "dbm_nextkey");
    BP_LOAD_SYM(h, p_dbm_error, "dbm_error");
    BP_LOAD_SYM(h, p_dbm_clearerr, "dbm_clearerr");
    g_ndbm_so = h;
    return 1;
}

int32_t bp_ndbm_init(void) {
    pthread_mutex_lock(&g_ndbm_load_mu);
    if (g_ndbm_state == 0) {
        g_ndbm_state = bp_ndbm_load_locked() ? 1 : -1;
    }
    int ok = (g_ndbm_state == 1);
    pthread_mutex_unlock(&g_ndbm_load_mu);
    return ok ? 1 : 0;
}

typedef struct {
    void *dbf;
    pthread_mutex_t mu;
    int closed;
    int readonly;
} bp_ndbm_handle;

/* mode_code: 0='r', 1='w'/'rw', 2='c', 3='n' */
uint64_t bp_ndbm_open(const uint8_t *path, size_t plen, int32_t mode_code,
    int32_t perm, int32_t *err_out, size_t ecap) {
    if (err_out != NULL && ecap >= 1) { err_out[0] = 0; }
    if (g_ndbm_state != 1) { return 0; }
    int oflags = O_RDONLY;
    if (mode_code == 1) { oflags = O_RDWR; }
    else if (mode_code == 2) { oflags = O_RDWR | O_CREAT; }
    else if (mode_code == 3) { oflags = O_RDWR | O_CREAT | O_TRUNC; }

    char *pstr = (char *)malloc(plen + 1);
    if (pstr == NULL) {
        if (err_out != NULL && ecap >= 1) { err_out[0] = ENOMEM; }
        return 0;
    }
    if (plen > 0 && path != NULL) { memcpy(pstr, path, plen); }
    pstr[plen] = '\0';

    errno = 0;
    void *dbf = p_dbm_open(pstr, oflags, (int)perm);
    int serr = errno;
    free(pstr);
    if (dbf == NULL) {
        if (err_out != NULL && ecap >= 1) { err_out[0] = (int32_t)serr; }
        return 0;
    }
    bp_ndbm_handle *h = (bp_ndbm_handle *)malloc(sizeof(bp_ndbm_handle));
    if (h == NULL) {
        p_dbm_close(dbf);
        if (err_out != NULL && ecap >= 1) { err_out[0] = ENOMEM; }
        return 0;
    }
    h->dbf = dbf;
    pthread_mutex_init(&h->mu, NULL);
    h->closed = 0;
    h->readonly = (mode_code == 0) ? 1 : 0;
    return (uint64_t)(uintptr_t)h;
}

void bp_ndbm_close(uint64_t hid) {
    if (hid == 0) { return; }
    bp_ndbm_handle *h = (bp_ndbm_handle *)(uintptr_t)hid;
    pthread_mutex_lock(&h->mu);
    if (!h->closed && h->dbf != NULL) {
        p_dbm_close(h->dbf);
        h->dbf = NULL;
        h->closed = 1;
    }
    pthread_mutex_unlock(&h->mu);
}

void bp_ndbm_free(uint64_t hid) {
    if (hid == 0) { return; }
    bp_ndbm_handle *h = (bp_ndbm_handle *)(uintptr_t)hid;
    pthread_mutex_lock(&h->mu);
    if (!h->closed && h->dbf != NULL) {
        p_dbm_close(h->dbf);
        h->dbf = NULL;
        h->closed = 1;
    }
    pthread_mutex_unlock(&h->mu);
    pthread_mutex_destroy(&h->mu);
    free(h);
}

int32_t bp_ndbm_is_closed(uint64_t hid) {
    if (hid == 0) { return 1; }
    bp_ndbm_handle *h = (bp_ndbm_handle *)(uintptr_t)hid;
    pthread_mutex_lock(&h->mu);
    int c = h->closed;
    pthread_mutex_unlock(&h->mu);
    return (int32_t)c;
}

int64_t bp_ndbm_fetch(uint64_t hid, const uint8_t *key, size_t klen,
    uint8_t *dst, size_t cap, uint64_t *out_big, size_t bcap) {
    if (out_big != NULL && bcap >= 1) { out_big[0] = 0; }
    if (hid == 0) { return -2; }
    bp_ndbm_handle *h = (bp_ndbm_handle *)(uintptr_t)hid;
    pthread_mutex_lock(&h->mu);
    if (h->closed || h->dbf == NULL) {
        pthread_mutex_unlock(&h->mu);
        return -2;
    }
    bp_datum kd;
    kd.dptr = (klen > 0) ? (char *)(uintptr_t)key : "";
    kd.dsize = (int)klen;
    bp_datum vd = p_dbm_fetch(h->dbf, kd);
    if (vd.dptr == NULL) {
        pthread_mutex_unlock(&h->mu);
        return -1;
    }
    size_t vlen = (vd.dsize > 0) ? (size_t)vd.dsize : 0;
    if (vlen <= cap) {
        if (dst != NULL && vlen > 0) { memcpy(dst, vd.dptr, vlen); }
    } else {
        uint64_t bid = bp_dbm_buf_make(vd.dptr, vlen);
        if (bid == 0) {
            pthread_mutex_unlock(&h->mu);
            return -3;
        }
        if (out_big != NULL && bcap >= 1) { out_big[0] = bid; }
    }
    pthread_mutex_unlock(&h->mu);
    return (int64_t)vlen;
}

int32_t bp_ndbm_store(uint64_t hid, const uint8_t *key, size_t klen,
    const uint8_t *val, size_t vlen, int32_t replace) {
    if (hid == 0) { return -2; }
    bp_ndbm_handle *h = (bp_ndbm_handle *)(uintptr_t)hid;
    pthread_mutex_lock(&h->mu);
    if (h->closed || h->dbf == NULL) {
        pthread_mutex_unlock(&h->mu);
        return -2;
    }
    if (h->readonly) {
        pthread_mutex_unlock(&h->mu);
        return -3;
    }
    bp_datum kd;
    kd.dptr = (klen > 0) ? (char *)(uintptr_t)key : "";
    kd.dsize = (int)klen;
    bp_datum vd;
    vd.dptr = (vlen > 0) ? (char *)(uintptr_t)val : "";
    vd.dsize = (int)vlen;
    int rc = p_dbm_store(h->dbf, kd, vd, replace ? BP_DBM_REPLACE : BP_DBM_INSERT);
    if (rc < 0) {
        p_dbm_clearerr(h->dbf);
        pthread_mutex_unlock(&h->mu);
        return -3;
    }
    pthread_mutex_unlock(&h->mu);
    return (int32_t)rc;
}

/* Returns: 0 ok, -1 not found, -2 closed, -3 readonly/error. */
int32_t bp_ndbm_delete(uint64_t hid, const uint8_t *key, size_t klen) {
    if (hid == 0) { return -2; }
    bp_ndbm_handle *h = (bp_ndbm_handle *)(uintptr_t)hid;
    pthread_mutex_lock(&h->mu);
    if (h->closed || h->dbf == NULL) {
        pthread_mutex_unlock(&h->mu);
        return -2;
    }
    if (h->readonly) {
        pthread_mutex_unlock(&h->mu);
        return -3;
    }
    bp_datum kd;
    kd.dptr = (klen > 0) ? (char *)(uintptr_t)key : "";
    kd.dsize = (int)klen;
    int rc = p_dbm_delete(h->dbf, kd);
    if (rc < 0) {
        int err = p_dbm_error(h->dbf);
        p_dbm_clearerr(h->dbf);
        pthread_mutex_unlock(&h->mu);
        return (err != 0) ? -3 : -1;
    }
    pthread_mutex_unlock(&h->mu);
    return 0;
}

int32_t bp_ndbm_exists(uint64_t hid, const uint8_t *key, size_t klen) {
    if (hid == 0) { return -2; }
    bp_ndbm_handle *h = (bp_ndbm_handle *)(uintptr_t)hid;
    pthread_mutex_lock(&h->mu);
    if (h->closed || h->dbf == NULL) {
        pthread_mutex_unlock(&h->mu);
        return -2;
    }
    bp_datum kd;
    kd.dptr = (klen > 0) ? (char *)(uintptr_t)key : "";
    kd.dsize = (int)klen;
    bp_datum vd = p_dbm_fetch(h->dbf, kd);
    int res = (vd.dptr != NULL) ? 1 : 0;
    pthread_mutex_unlock(&h->mu);
    return res;
}

/* Snapshot all keys under lock into a single length-prefixed detached buffer:
 * [u32 klen][bytes]...  Returns total bytes in out_buf (>=0), or -2 closed, -3 err. */
int64_t bp_ndbm_all_keys(uint64_t hid, uint64_t *out_big, size_t bcap) {
    if (out_big != NULL && bcap >= 1) { out_big[0] = 0; }
    if (hid == 0) { return -2; }
    bp_ndbm_handle *h = (bp_ndbm_handle *)(uintptr_t)hid;
    pthread_mutex_lock(&h->mu);
    if (h->closed || h->dbf == NULL) {
        pthread_mutex_unlock(&h->mu);
        return -2;
    }
    size_t cap = 256;
    size_t len = 0;
    uint8_t *buf = (uint8_t *)malloc(cap);
    if (buf == NULL) {
        pthread_mutex_unlock(&h->mu);
        return -3;
    }
    bp_datum k = p_dbm_firstkey(h->dbf);
    while (k.dptr != NULL) {
        size_t kl = (k.dsize > 0) ? (size_t)k.dsize : 0;
        size_t need = len + 4u + kl;
        if (need > cap) {
            size_t ncap = cap;
            while (ncap < need) { ncap *= 2u; }
            uint8_t *nb = (uint8_t *)realloc(buf, ncap);
            if (nb == NULL) {
                free(buf);
                pthread_mutex_unlock(&h->mu);
                return -3;
            }
            buf = nb;
            cap = ncap;
        }
        uint32_t kl32 = (uint32_t)kl;
        memcpy(buf + len, &kl32, 4u);
        len += 4u;
        if (kl > 0) {
            memcpy(buf + len, k.dptr, kl);
            len += kl;
        }
        k = p_dbm_nextkey(h->dbf);
    }
    pthread_mutex_unlock(&h->mu);
    if (len == 0) {
        free(buf);
        return 0;
    }
    bp_dbm_buf *b = (bp_dbm_buf *)malloc(sizeof(bp_dbm_buf));
    if (b == NULL) {
        free(buf);
        return -3;
    }
    b->data = buf;
    b->len = len;
    if (out_big != NULL && bcap >= 1) { out_big[0] = (uint64_t)(uintptr_t)b; }
    return (int64_t)len;
}

int64_t bp_ndbm_count(uint64_t hid) {
    if (hid == 0) { return -2; }
    bp_ndbm_handle *h = (bp_ndbm_handle *)(uintptr_t)hid;
    pthread_mutex_lock(&h->mu);
    if (h->closed || h->dbf == NULL) {
        pthread_mutex_unlock(&h->mu);
        return -2;
    }
    int64_t n = 0;
    bp_datum k = p_dbm_firstkey(h->dbf);
    while (k.dptr != NULL) {
        n++;
        k = p_dbm_nextkey(h->dbf);
    }
    pthread_mutex_unlock(&h->mu);
    return n;
}

int32_t bp_ndbm_nonempty(uint64_t hid) {
    if (hid == 0) { return -2; }
    bp_ndbm_handle *h = (bp_ndbm_handle *)(uintptr_t)hid;
    pthread_mutex_lock(&h->mu);
    if (h->closed || h->dbf == NULL) {
        pthread_mutex_unlock(&h->mu);
        return -2;
    }
    bp_datum k = p_dbm_firstkey(h->dbf);
    int res = (k.dptr != NULL) ? 1 : 0;
    pthread_mutex_unlock(&h->mu);
    return res;
}
