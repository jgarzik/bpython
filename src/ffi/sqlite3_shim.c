#include <pthread.h>
#include <sqlite3.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

/* Event kinds yielded from C worker pthread to Blood */
#define SEV_DONE       0
#define SEV_FUNC       1
#define SEV_AGG_STEP   2
#define SEV_AGG_FINAL  3
#define SEV_WIN_VALUE  4
#define SEV_WIN_INV    5
#define SEV_COLLATION  6
#define SEV_TRACE      7
#define SEV_AUTHORIZER 8
#define SEV_PROGRESS   9

/* Worker op kinds sent from Blood to C worker pthread */
#define SOP_NONE    0
#define SOP_PREPARE 1
#define SOP_STEP    2
#define SOP_QUIT    3

/* Value serialization tags */
#define SVAL_NULL   0
#define SVAL_INT    1
#define SVAL_FLOAT  2
#define SVAL_TEXT   3
#define SVAL_BLOB   4
#define SVAL_ERROR  5

typedef struct bp_sql_conn bp_sql_conn_t;

typedef struct bp_sql_cb {
    bp_sql_conn_t *conn;
    int32_t cb_id;
    struct bp_sql_cb *next;
} bp_sql_cb_t;

struct bp_sql_conn {
    sqlite3 *db;
    int refcnt; /* protected by mu; 1 for Connection + 1 per live stmt/blob */
    int has_callbacks;
    int in_op;  /* 1 while a worker op is active */
    uint64_t next_agg_key;

    /* Callback metadata list to free on close */
    bp_sql_cb_t *cbs;

    /* Persistent worker pthread (started lazily on first callback-enabled op) */
    pthread_t worker;
    int worker_started;
    pthread_mutex_t mu;
    pthread_cond_t cv_to_blood;
    pthread_cond_t cv_to_c;

    /* Handshake state: 0=idle, 1=c_running, 2=ev_ready, 3=reply_ready, 4=op_done */
    int state;
    int op_kind;

    /* Prepare / Step inputs & outputs */
    char *prep_sql;
    size_t prep_sql_len;
    sqlite3_stmt *prep_out_stmt;
    int32_t prep_out_rc;
    int64_t prep_out_tail;

    sqlite3_stmt *step_stmt;
    int32_t step_out_rc;

    /* Event buffer (C -> Blood) */
    int32_t ev_kind;
    uint8_t *ev_buf;
    size_t ev_cap;
    size_t ev_len;

    /* Reply buffer (Blood -> C) */
    int32_t reply_tag;
    int64_t reply_i64;
    double reply_f64;
    uint8_t *reply_buf;
    size_t reply_cap;
    size_t reply_len;

    /* Serialized DB snapshot staging */
    uint8_t *ser_buf;
    size_t ser_len;
};

typedef struct {
    bp_sql_conn_t *conn;
    sqlite3_stmt *stmt;
} bp_sql_stmt_t;

typedef struct {
    bp_sql_conn_t *conn;
    sqlite3_blob *blob;
    int closed;
} bp_sql_blob_t;

typedef struct {
    sqlite3_backup *bk;
    int finished;
} bp_sql_backup_t;

/* ---- Event buffer serialization ---------------------------------------- */

static int sev_reserve(bp_sql_conn_t *c, size_t more) {
    if (more > SIZE_MAX - c->ev_len) return 0;
    size_t need = c->ev_len + more;
    if (need <= c->ev_cap) return 1;
    size_t ncap = c->ev_cap ? c->ev_cap : 1024;
    while (ncap < need) {
        if (ncap > SIZE_MAX / 2) { ncap = need; break; }
        ncap *= 2;
    }
    uint8_t *p = (uint8_t *)realloc(c->ev_buf, ncap);
    if (!p) return 0;
    c->ev_buf = p;
    c->ev_cap = ncap;
    return 1;
}

static void sev_reset(bp_sql_conn_t *c) { c->ev_len = 0; }

static void sev_put_i32(bp_sql_conn_t *c, int32_t v) {
    if (!sev_reserve(c, 4)) return;
    uint32_t u = (uint32_t)v;
    c->ev_buf[c->ev_len++] = (uint8_t)(u & 0xFF);
    c->ev_buf[c->ev_len++] = (uint8_t)((u >> 8) & 0xFF);
    c->ev_buf[c->ev_len++] = (uint8_t)((u >> 16) & 0xFF);
    c->ev_buf[c->ev_len++] = (uint8_t)((u >> 24) & 0xFF);
}

static void sev_put_u64(bp_sql_conn_t *c, uint64_t u) {
    if (!sev_reserve(c, 8)) return;
    for (int i = 0; i < 8; i++) {
        c->ev_buf[c->ev_len++] = (uint8_t)((u >> (i * 8)) & 0xFF);
    }
}

static void sev_put_bytes(bp_sql_conn_t *c, const void *p, int len) {
    if (p == NULL) {
        sev_put_i32(c, -1);
        return;
    }
    if (len < 0) len = 0;
    sev_put_i32(c, (int32_t)len);
    if (len > 0 && sev_reserve(c, (size_t)len)) {
        memcpy(c->ev_buf + c->ev_len, p, (size_t)len);
        c->ev_len += (size_t)len;
    }
}

static void sev_put_cstr(bp_sql_conn_t *c, const char *s) {
    if (!s) { sev_put_i32(c, -1); return; }
    sev_put_bytes(c, s, (int)strlen(s));
}

static void sev_put_sqlval(bp_sql_conn_t *c, sqlite3_value *v) {
    int tp = sqlite3_value_type(v);
    if (tp == SQLITE_NULL) {
        sev_put_i32(c, SVAL_NULL);
    } else if (tp == SQLITE_INTEGER) {
        sev_put_i32(c, SVAL_INT);
        sev_put_u64(c, (uint64_t)sqlite3_value_int64(v));
    } else if (tp == SQLITE_FLOAT) {
        sev_put_i32(c, SVAL_FLOAT);
        double d = sqlite3_value_double(v);
        uint64_t bits = 0;
        memcpy(&bits, &d, 8);
        sev_put_u64(c, bits);
    } else if (tp == SQLITE_TEXT) {
        sev_put_i32(c, SVAL_TEXT);
        const unsigned char *s = sqlite3_value_text(v);
        int n = sqlite3_value_bytes(v);
        sev_put_bytes(c, s ? (const void *)s : (const void *)"", n);
    } else {
        sev_put_i32(c, SVAL_BLOB);
        const void *b = sqlite3_value_blob(v);
        int n = sqlite3_value_bytes(v);
        sev_put_bytes(c, b ? b : (const void *)"", n);
    }
}

/* Yield from worker pthread to Blood and wait for reply.
 * Returns 1 if yielded to Blood, 0 if invoked off the worker thread
 * (e.g. teardown/direct call) to avoid self-deadlock. */
static int bp_sql_yield(bp_sql_conn_t *c, int32_t ev_kind) {
    if (!c->worker_started || !pthread_equal(pthread_self(), c->worker)) {
        c->reply_tag = SVAL_NULL;
        c->reply_i64 = 0;
        c->reply_f64 = 0.0;
        c->reply_len = 0;
        return 0;
    }
    pthread_mutex_lock(&c->mu);
    c->ev_kind = ev_kind;
    c->state = 2; /* ev_ready */
    pthread_cond_signal(&c->cv_to_blood);
    while (c->state == 2) {
        pthread_cond_wait(&c->cv_to_c, &c->mu);
    }
    c->state = 1; /* c_running */
    pthread_mutex_unlock(&c->mu);
    return 1;
}

static void bp_sql_apply_result(bp_sql_conn_t *c, sqlite3_context *ctx) {
    switch (c->reply_tag) {
        case SVAL_NULL:
            sqlite3_result_null(ctx);
            break;
        case SVAL_INT:
            sqlite3_result_int64(ctx, c->reply_i64);
            break;
        case SVAL_FLOAT:
            sqlite3_result_double(ctx, c->reply_f64);
            break;
        case SVAL_TEXT:
            sqlite3_result_text64(ctx,
                c->reply_buf ? (const char *)c->reply_buf : "",
                (sqlite3_uint64)c->reply_len, SQLITE_TRANSIENT, SQLITE_UTF8);
            break;
        case SVAL_BLOB:
            sqlite3_result_blob64(ctx,
                c->reply_buf ? (const void *)c->reply_buf : (const void *)"",
                (sqlite3_uint64)c->reply_len, SQLITE_TRANSIENT);
            break;
        case SVAL_ERROR:
        default: {
            int elen = (c->reply_buf && c->reply_len > 0)
                ? ((c->reply_len > (size_t)0x7FFFFFFF) ? 0x7FFFFFFF : (int)c->reply_len)
                : -1;
            sqlite3_result_error(ctx,
                (c->reply_buf && c->reply_len > 0)
                    ? (const char *)c->reply_buf
                    : "user-defined function raised exception",
                elen);
            break;
        }
    }
}

/* ---- SQLite C callbacks ------------------------------------------------ */

static void cb_sql_func(sqlite3_context *ctx, int argc, sqlite3_value **argv) {
    bp_sql_cb_t *cb = (bp_sql_cb_t *)sqlite3_user_data(ctx);
    bp_sql_conn_t *c = cb->conn;
    sev_reset(c);
    sev_put_i32(c, cb->cb_id);
    sev_put_i32(c, argc);
    for (int i = 0; i < argc; i++) sev_put_sqlval(c, argv[i]);
    bp_sql_yield(c, SEV_FUNC);
    bp_sql_apply_result(c, ctx);
}

static uint64_t cb_get_agg_key(bp_sql_conn_t *c, sqlite3_context *ctx,
                               int create) {
    uint64_t *slot = (uint64_t *)sqlite3_aggregate_context(ctx,
        create ? (int)sizeof(uint64_t) : 0);
    if (!slot) return 0;
    if (*slot == 0 && create) {
        c->next_agg_key += 1;
        *slot = c->next_agg_key;
    }
    return *slot;
}

static void cb_sql_agg_step(sqlite3_context *ctx, int argc,
                            sqlite3_value **argv) {
    bp_sql_cb_t *cb = (bp_sql_cb_t *)sqlite3_user_data(ctx);
    bp_sql_conn_t *c = cb->conn;
    uint64_t key = cb_get_agg_key(c, ctx, 1);
    sev_reset(c);
    sev_put_i32(c, cb->cb_id);
    sev_put_u64(c, key);
    sev_put_i32(c, argc);
    for (int i = 0; i < argc; i++) sev_put_sqlval(c, argv[i]);
    bp_sql_yield(c, SEV_AGG_STEP);
    if (c->reply_tag == SVAL_ERROR) {
        bp_sql_apply_result(c, ctx);
    }
}

static void cb_sql_agg_final(sqlite3_context *ctx) {
    bp_sql_cb_t *cb = (bp_sql_cb_t *)sqlite3_user_data(ctx);
    bp_sql_conn_t *c = cb->conn;
    uint64_t key = cb_get_agg_key(c, ctx, 0);
    sev_reset(c);
    sev_put_i32(c, cb->cb_id);
    sev_put_u64(c, key);
    bp_sql_yield(c, SEV_AGG_FINAL);
    bp_sql_apply_result(c, ctx);
}

static void cb_sql_win_value(sqlite3_context *ctx) {
    bp_sql_cb_t *cb = (bp_sql_cb_t *)sqlite3_user_data(ctx);
    bp_sql_conn_t *c = cb->conn;
    uint64_t key = cb_get_agg_key(c, ctx, 0);
    sev_reset(c);
    sev_put_i32(c, cb->cb_id);
    sev_put_u64(c, key);
    bp_sql_yield(c, SEV_WIN_VALUE);
    bp_sql_apply_result(c, ctx);
}

static void cb_sql_win_inverse(sqlite3_context *ctx, int argc,
                               sqlite3_value **argv) {
    bp_sql_cb_t *cb = (bp_sql_cb_t *)sqlite3_user_data(ctx);
    bp_sql_conn_t *c = cb->conn;
    uint64_t key = cb_get_agg_key(c, ctx, 1);
    sev_reset(c);
    sev_put_i32(c, cb->cb_id);
    sev_put_u64(c, key);
    sev_put_i32(c, argc);
    for (int i = 0; i < argc; i++) sev_put_sqlval(c, argv[i]);
    bp_sql_yield(c, SEV_WIN_INV);
    if (c->reply_tag == SVAL_ERROR) {
        bp_sql_apply_result(c, ctx);
    }
}

static int cb_sql_collation(void *ud, int n1, const void *s1,
                            int n2, const void *s2) {
    bp_sql_cb_t *cb = (bp_sql_cb_t *)ud;
    bp_sql_conn_t *c = cb->conn;
    sev_reset(c);
    sev_put_i32(c, cb->cb_id);
    sev_put_bytes(c, s1 ? s1 : (const void *)"", n1);
    sev_put_bytes(c, s2 ? s2 : (const void *)"", n2);
    bp_sql_yield(c, SEV_COLLATION);
    if (c->reply_i64 < 0) return -1;
    if (c->reply_i64 > 0) return 1;
    return 0;
}

static int cb_sql_trace(unsigned mask, void *ud, void *p, void *x) {
    (void)mask; (void)x;
    bp_sql_conn_t *c = (bp_sql_conn_t *)ud;
    sqlite3_stmt *stmt = (sqlite3_stmt *)p;
    char *expanded = sqlite3_expanded_sql(stmt);
    const char *sql = expanded ? expanded : sqlite3_sql(stmt);
    sev_reset(c);
    sev_put_cstr(c, sql ? sql : "");
    if (expanded) sqlite3_free(expanded);
    bp_sql_yield(c, SEV_TRACE);
    return 0;
}

static int cb_sql_authorizer(void *ud, int action, const char *a1,
                             const char *a2, const char *db, const char *src) {
    bp_sql_conn_t *c = (bp_sql_conn_t *)ud;
    sev_reset(c);
    sev_put_i32(c, action);
    sev_put_cstr(c, a1);
    sev_put_cstr(c, a2);
    sev_put_cstr(c, db);
    sev_put_cstr(c, src);
    if (!bp_sql_yield(c, SEV_AUTHORIZER)) return SQLITE_OK;
    if (c->reply_i64 == SQLITE_OK || c->reply_i64 == SQLITE_DENY ||
        c->reply_i64 == SQLITE_IGNORE) {
        return (int)c->reply_i64;
    }
    return SQLITE_DENY;
}

static int cb_sql_progress(void *ud) {
    bp_sql_conn_t *c = (bp_sql_conn_t *)ud;
    sev_reset(c);
    bp_sql_yield(c, SEV_PROGRESS);
    return c->reply_i64 ? 1 : 0;
}

/* ---- Worker pthread loop ----------------------------------------------- */

static void *bp_sql_worker(void *arg) {
    bp_sql_conn_t *c = (bp_sql_conn_t *)arg;
    pthread_mutex_lock(&c->mu);
    for (;;) {
        while (c->state != 1) {
            pthread_cond_wait(&c->cv_to_c, &c->mu);
        }
        int op = c->op_kind;
        pthread_mutex_unlock(&c->mu);

        if (op == SOP_QUIT) {
            break;
        }
        if (op == SOP_PREPARE) {
            sqlite3_stmt *st = NULL;
            const char *tail = NULL;
            int rc = sqlite3_prepare_v2(c->db, c->prep_sql,
                (int)c->prep_sql_len, &st, &tail);
            c->prep_out_stmt = st;
            c->prep_out_rc = (int32_t)rc;
            c->prep_out_tail = (tail && c->prep_sql)
                ? (int64_t)(tail - c->prep_sql) : (int64_t)c->prep_sql_len;
        } else if (op == SOP_STEP) {
            c->step_out_rc = (int32_t)sqlite3_step(c->step_stmt);
        }

        pthread_mutex_lock(&c->mu);
        c->ev_kind = SEV_DONE;
        c->state = 4; /* op_done */
        pthread_cond_signal(&c->cv_to_blood);
    }
    return NULL;
}

static int bp_sql_ensure_worker(bp_sql_conn_t *c) {
    if (c->worker_started) return 1;
    pthread_attr_t attr;
    pthread_attr_init(&attr);
    pthread_attr_setstacksize(&attr, 2 * 1024 * 1024);
    int r = pthread_create(&c->worker, &attr, bp_sql_worker, c);
    pthread_attr_destroy(&attr);
    if (r != 0) return 0;
    c->worker_started = 1;
    return 1;
}

static int32_t bp_sql_wait_worker(bp_sql_conn_t *c) {
    pthread_mutex_lock(&c->mu);
    while (c->state != 2 && c->state != 4) {
        pthread_cond_wait(&c->cv_to_blood, &c->mu);
    }
    int32_t ev = c->ev_kind;
    if (c->state == 4) {
        c->state = 0;
    }
    pthread_mutex_unlock(&c->mu);
    return ev;
}

/* ---- Module info & constants ------------------------------------------- */

typedef struct { const char *name; int64_t val; } bp_sql_const_t;

static const bp_sql_const_t g_sql_consts[] = {
    {"SQLITE_OK", SQLITE_OK},
    {"SQLITE_ERROR", SQLITE_ERROR},
    {"SQLITE_INTERNAL", SQLITE_INTERNAL},
    {"SQLITE_PERM", SQLITE_PERM},
    {"SQLITE_ABORT", SQLITE_ABORT},
    {"SQLITE_BUSY", SQLITE_BUSY},
    {"SQLITE_LOCKED", SQLITE_LOCKED},
    {"SQLITE_NOMEM", SQLITE_NOMEM},
    {"SQLITE_READONLY", SQLITE_READONLY},
    {"SQLITE_INTERRUPT", SQLITE_INTERRUPT},
    {"SQLITE_IOERR", SQLITE_IOERR},
    {"SQLITE_CORRUPT", SQLITE_CORRUPT},
    {"SQLITE_NOTFOUND", SQLITE_NOTFOUND},
    {"SQLITE_FULL", SQLITE_FULL},
    {"SQLITE_CANTOPEN", SQLITE_CANTOPEN},
    {"SQLITE_PROTOCOL", SQLITE_PROTOCOL},
    {"SQLITE_EMPTY", SQLITE_EMPTY},
    {"SQLITE_SCHEMA", SQLITE_SCHEMA},
    {"SQLITE_TOOBIG", SQLITE_TOOBIG},
    {"SQLITE_CONSTRAINT", SQLITE_CONSTRAINT},
    {"SQLITE_MISMATCH", SQLITE_MISMATCH},
    {"SQLITE_MISUSE", SQLITE_MISUSE},
    {"SQLITE_NOLFS", SQLITE_NOLFS},
    {"SQLITE_AUTH", SQLITE_AUTH},
    {"SQLITE_FORMAT", SQLITE_FORMAT},
    {"SQLITE_RANGE", SQLITE_RANGE},
    {"SQLITE_NOTADB", SQLITE_NOTADB},
    {"SQLITE_NOTICE", SQLITE_NOTICE},
    {"SQLITE_WARNING", SQLITE_WARNING},
    {"SQLITE_ROW", SQLITE_ROW},
    {"SQLITE_DONE", SQLITE_DONE},
    /* Action codes */
    {"SQLITE_CREATE_INDEX", SQLITE_CREATE_INDEX},
    {"SQLITE_CREATE_TABLE", SQLITE_CREATE_TABLE},
    {"SQLITE_CREATE_TEMP_INDEX", SQLITE_CREATE_TEMP_INDEX},
    {"SQLITE_CREATE_TEMP_TABLE", SQLITE_CREATE_TEMP_TABLE},
    {"SQLITE_CREATE_TEMP_TRIGGER", SQLITE_CREATE_TEMP_TRIGGER},
    {"SQLITE_CREATE_TEMP_VIEW", SQLITE_CREATE_TEMP_VIEW},
    {"SQLITE_CREATE_TRIGGER", SQLITE_CREATE_TRIGGER},
    {"SQLITE_CREATE_VIEW", SQLITE_CREATE_VIEW},
    {"SQLITE_DELETE", SQLITE_DELETE},
    {"SQLITE_DROP_INDEX", SQLITE_DROP_INDEX},
    {"SQLITE_DROP_TABLE", SQLITE_DROP_TABLE},
    {"SQLITE_DROP_TEMP_INDEX", SQLITE_DROP_TEMP_INDEX},
    {"SQLITE_DROP_TEMP_TABLE", SQLITE_DROP_TEMP_TABLE},
    {"SQLITE_DROP_TEMP_TRIGGER", SQLITE_DROP_TEMP_TRIGGER},
    {"SQLITE_DROP_TEMP_VIEW", SQLITE_DROP_TEMP_VIEW},
    {"SQLITE_DROP_TRIGGER", SQLITE_DROP_TRIGGER},
    {"SQLITE_DROP_VIEW", SQLITE_DROP_VIEW},
    {"SQLITE_INSERT", SQLITE_INSERT},
    {"SQLITE_PRAGMA", SQLITE_PRAGMA},
    {"SQLITE_READ", SQLITE_READ},
    {"SQLITE_SELECT", SQLITE_SELECT},
    {"SQLITE_TRANSACTION", SQLITE_TRANSACTION},
    {"SQLITE_UPDATE", SQLITE_UPDATE},
    {"SQLITE_ATTACH", SQLITE_ATTACH},
    {"SQLITE_DETACH", SQLITE_DETACH},
    {"SQLITE_ALTER_TABLE", SQLITE_ALTER_TABLE},
    {"SQLITE_REINDEX", SQLITE_REINDEX},
    {"SQLITE_ANALYZE", SQLITE_ANALYZE},
    {"SQLITE_CREATE_VTABLE", SQLITE_CREATE_VTABLE},
    {"SQLITE_DROP_VTABLE", SQLITE_DROP_VTABLE},
    {"SQLITE_FUNCTION", SQLITE_FUNCTION},
    {"SQLITE_SAVEPOINT", SQLITE_SAVEPOINT},
    {"SQLITE_RECURSIVE", SQLITE_RECURSIVE},
    {"SQLITE_DENY", SQLITE_DENY},
    {"SQLITE_IGNORE", SQLITE_IGNORE},
    /* Limits */
    {"SQLITE_LIMIT_LENGTH", SQLITE_LIMIT_LENGTH},
    {"SQLITE_LIMIT_SQL_LENGTH", SQLITE_LIMIT_SQL_LENGTH},
    {"SQLITE_LIMIT_COLUMN", SQLITE_LIMIT_COLUMN},
    {"SQLITE_LIMIT_EXPR_DEPTH", SQLITE_LIMIT_EXPR_DEPTH},
    {"SQLITE_LIMIT_COMPOUND_SELECT", SQLITE_LIMIT_COMPOUND_SELECT},
    {"SQLITE_LIMIT_VDBE_OP", SQLITE_LIMIT_VDBE_OP},
    {"SQLITE_LIMIT_FUNCTION_ARG", SQLITE_LIMIT_FUNCTION_ARG},
    {"SQLITE_LIMIT_ATTACHED", SQLITE_LIMIT_ATTACHED},
    {"SQLITE_LIMIT_LIKE_PATTERN_LENGTH", SQLITE_LIMIT_LIKE_PATTERN_LENGTH},
    {"SQLITE_LIMIT_VARIABLE_NUMBER", SQLITE_LIMIT_VARIABLE_NUMBER},
    {"SQLITE_LIMIT_TRIGGER_DEPTH", SQLITE_LIMIT_TRIGGER_DEPTH},
    {"SQLITE_LIMIT_WORKER_THREADS", SQLITE_LIMIT_WORKER_THREADS},
    /* DB config */
    {"SQLITE_DBCONFIG_DEFENSIVE", SQLITE_DBCONFIG_DEFENSIVE},
    {"SQLITE_DBCONFIG_DQS_DDL", SQLITE_DBCONFIG_DQS_DDL},
    {"SQLITE_DBCONFIG_DQS_DML", SQLITE_DBCONFIG_DQS_DML},
    {"SQLITE_DBCONFIG_ENABLE_FKEY", SQLITE_DBCONFIG_ENABLE_FKEY},
    {"SQLITE_DBCONFIG_ENABLE_FTS3_TOKENIZER", SQLITE_DBCONFIG_ENABLE_FTS3_TOKENIZER},
    {"SQLITE_DBCONFIG_ENABLE_LOAD_EXTENSION", SQLITE_DBCONFIG_ENABLE_LOAD_EXTENSION},
    {"SQLITE_DBCONFIG_ENABLE_QPSG", SQLITE_DBCONFIG_ENABLE_QPSG},
    {"SQLITE_DBCONFIG_ENABLE_TRIGGER", SQLITE_DBCONFIG_ENABLE_TRIGGER},
    {"SQLITE_DBCONFIG_ENABLE_VIEW", SQLITE_DBCONFIG_ENABLE_VIEW},
    {"SQLITE_DBCONFIG_LEGACY_ALTER_TABLE", SQLITE_DBCONFIG_LEGACY_ALTER_TABLE},
    {"SQLITE_DBCONFIG_LEGACY_FILE_FORMAT", SQLITE_DBCONFIG_LEGACY_FILE_FORMAT},
    {"SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE", SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE},
    {"SQLITE_DBCONFIG_RESET_DATABASE", SQLITE_DBCONFIG_RESET_DATABASE},
    {"SQLITE_DBCONFIG_TRIGGER_EQP", SQLITE_DBCONFIG_TRIGGER_EQP},
    {"SQLITE_DBCONFIG_TRUSTED_SCHEMA", SQLITE_DBCONFIG_TRUSTED_SCHEMA},
    {"SQLITE_DBCONFIG_WRITABLE_SCHEMA", SQLITE_DBCONFIG_WRITABLE_SCHEMA},
    /* Extended error codes */
    {"SQLITE_ABORT_ROLLBACK", SQLITE_ABORT_ROLLBACK},
    {"SQLITE_AUTH_USER", SQLITE_AUTH_USER},
    {"SQLITE_BUSY_RECOVERY", SQLITE_BUSY_RECOVERY},
    {"SQLITE_BUSY_SNAPSHOT", SQLITE_BUSY_SNAPSHOT},
    {"SQLITE_BUSY_TIMEOUT", SQLITE_BUSY_TIMEOUT},
    {"SQLITE_CANTOPEN_CONVPATH", SQLITE_CANTOPEN_CONVPATH},
    {"SQLITE_CANTOPEN_DIRTYWAL", SQLITE_CANTOPEN_DIRTYWAL},
    {"SQLITE_CANTOPEN_FULLPATH", SQLITE_CANTOPEN_FULLPATH},
    {"SQLITE_CANTOPEN_ISDIR", SQLITE_CANTOPEN_ISDIR},
    {"SQLITE_CANTOPEN_NOTEMPDIR", SQLITE_CANTOPEN_NOTEMPDIR},
    {"SQLITE_CANTOPEN_SYMLINK", SQLITE_CANTOPEN_SYMLINK},
    {"SQLITE_CONSTRAINT_CHECK", SQLITE_CONSTRAINT_CHECK},
    {"SQLITE_CONSTRAINT_COMMITHOOK", SQLITE_CONSTRAINT_COMMITHOOK},
    {"SQLITE_CONSTRAINT_FOREIGNKEY", SQLITE_CONSTRAINT_FOREIGNKEY},
    {"SQLITE_CONSTRAINT_FUNCTION", SQLITE_CONSTRAINT_FUNCTION},
    {"SQLITE_CONSTRAINT_NOTNULL", SQLITE_CONSTRAINT_NOTNULL},
    {"SQLITE_CONSTRAINT_PINNED", SQLITE_CONSTRAINT_PINNED},
    {"SQLITE_CONSTRAINT_PRIMARYKEY", SQLITE_CONSTRAINT_PRIMARYKEY},
    {"SQLITE_CONSTRAINT_ROWID", SQLITE_CONSTRAINT_ROWID},
    {"SQLITE_CONSTRAINT_TRIGGER", SQLITE_CONSTRAINT_TRIGGER},
    {"SQLITE_CONSTRAINT_UNIQUE", SQLITE_CONSTRAINT_UNIQUE},
    {"SQLITE_CONSTRAINT_VTAB", SQLITE_CONSTRAINT_VTAB},
    {"SQLITE_CORRUPT_INDEX", SQLITE_CORRUPT_INDEX},
    {"SQLITE_CORRUPT_SEQUENCE", SQLITE_CORRUPT_SEQUENCE},
    {"SQLITE_CORRUPT_VTAB", SQLITE_CORRUPT_VTAB},
    {"SQLITE_ERROR_MISSING_COLLSEQ", SQLITE_ERROR_MISSING_COLLSEQ},
    {"SQLITE_ERROR_RETRY", SQLITE_ERROR_RETRY},
    {"SQLITE_ERROR_SNAPSHOT", SQLITE_ERROR_SNAPSHOT},
    {"SQLITE_IOERR_ACCESS", SQLITE_IOERR_ACCESS},
    {"SQLITE_IOERR_AUTH", SQLITE_IOERR_AUTH},
    {"SQLITE_IOERR_BEGIN_ATOMIC", SQLITE_IOERR_BEGIN_ATOMIC},
    {"SQLITE_IOERR_BLOCKED", SQLITE_IOERR_BLOCKED},
    {"SQLITE_IOERR_CHECKRESERVEDLOCK", SQLITE_IOERR_CHECKRESERVEDLOCK},
    {"SQLITE_IOERR_CLOSE", SQLITE_IOERR_CLOSE},
    {"SQLITE_IOERR_COMMIT_ATOMIC", SQLITE_IOERR_COMMIT_ATOMIC},
    {"SQLITE_IOERR_CONVPATH", SQLITE_IOERR_CONVPATH},
    {"SQLITE_IOERR_CORRUPTFS", SQLITE_IOERR_CORRUPTFS},
    {"SQLITE_IOERR_DATA", SQLITE_IOERR_DATA},
    {"SQLITE_IOERR_DELETE", SQLITE_IOERR_DELETE},
    {"SQLITE_IOERR_DELETE_NOENT", SQLITE_IOERR_DELETE_NOENT},
    {"SQLITE_IOERR_DIR_CLOSE", SQLITE_IOERR_DIR_CLOSE},
    {"SQLITE_IOERR_DIR_FSYNC", SQLITE_IOERR_DIR_FSYNC},
    {"SQLITE_IOERR_FSTAT", SQLITE_IOERR_FSTAT},
    {"SQLITE_IOERR_FSYNC", SQLITE_IOERR_FSYNC},
    {"SQLITE_IOERR_GETTEMPPATH", SQLITE_IOERR_GETTEMPPATH},
    {"SQLITE_IOERR_LOCK", SQLITE_IOERR_LOCK},
    {"SQLITE_IOERR_MMAP", SQLITE_IOERR_MMAP},
    {"SQLITE_IOERR_NOMEM", SQLITE_IOERR_NOMEM},
    {"SQLITE_IOERR_RDLOCK", SQLITE_IOERR_RDLOCK},
    {"SQLITE_IOERR_READ", SQLITE_IOERR_READ},
    {"SQLITE_IOERR_ROLLBACK_ATOMIC", SQLITE_IOERR_ROLLBACK_ATOMIC},
    {"SQLITE_IOERR_SEEK", SQLITE_IOERR_SEEK},
    {"SQLITE_IOERR_SHMLOCK", SQLITE_IOERR_SHMLOCK},
    {"SQLITE_IOERR_SHMMAP", SQLITE_IOERR_SHMMAP},
    {"SQLITE_IOERR_SHMOPEN", SQLITE_IOERR_SHMOPEN},
    {"SQLITE_IOERR_SHMSIZE", SQLITE_IOERR_SHMSIZE},
    {"SQLITE_IOERR_SHORT_READ", SQLITE_IOERR_SHORT_READ},
    {"SQLITE_IOERR_TRUNCATE", SQLITE_IOERR_TRUNCATE},
    {"SQLITE_IOERR_UNLOCK", SQLITE_IOERR_UNLOCK},
    {"SQLITE_IOERR_VNODE", SQLITE_IOERR_VNODE},
    {"SQLITE_IOERR_WRITE", SQLITE_IOERR_WRITE},
    {"SQLITE_LOCKED_SHAREDCACHE", SQLITE_LOCKED_SHAREDCACHE},
    {"SQLITE_LOCKED_VTAB", SQLITE_LOCKED_VTAB},
    {"SQLITE_NOTICE_RECOVER_ROLLBACK", SQLITE_NOTICE_RECOVER_ROLLBACK},
    {"SQLITE_NOTICE_RECOVER_WAL", SQLITE_NOTICE_RECOVER_WAL},
    {"SQLITE_OK_LOAD_PERMANENTLY", SQLITE_OK_LOAD_PERMANENTLY},
    {"SQLITE_OK_SYMLINK", SQLITE_OK_SYMLINK},
    {"SQLITE_READONLY_CANTINIT", SQLITE_READONLY_CANTINIT},
    {"SQLITE_READONLY_CANTLOCK", SQLITE_READONLY_CANTLOCK},
    {"SQLITE_READONLY_DBMOVED", SQLITE_READONLY_DBMOVED},
    {"SQLITE_READONLY_DIRECTORY", SQLITE_READONLY_DIRECTORY},
    {"SQLITE_READONLY_RECOVERY", SQLITE_READONLY_RECOVERY},
    {"SQLITE_READONLY_ROLLBACK", SQLITE_READONLY_ROLLBACK},
    {"SQLITE_WARNING_AUTOINDEX", SQLITE_WARNING_AUTOINDEX},
};

int32_t bp_sql_libversion(uint8_t *buf, size_t cap) {
    const char *v = sqlite3_libversion();
    size_t n = strlen(v);
    if (n > cap) n = cap;
    if (n > 0 && buf) memcpy(buf, v, n);
    return (int32_t)n;
}

int32_t bp_sql_threadsafety(void) {
    int ts = sqlite3_threadsafe();
    if (ts == 0) return 0;
    if (ts == 1) return 3;
    return 1;
}

int32_t bp_sql_complete(const uint8_t *sql, size_t len) {
    char *z = (char *)malloc(len + 1);
    if (!z) return 0;
    if (len > 0 && sql) memcpy(z, sql, len);
    z[len] = '\0';
    int r = sqlite3_complete(z);
    free(z);
    return r ? 1 : 0;
}

int32_t bp_sql_const_count(void) {
    return (int32_t)(sizeof(g_sql_consts) / sizeof(g_sql_consts[0]));
}

int32_t bp_sql_const_at(int32_t idx, uint8_t *nbuf, size_t ncap,
                        int64_t *vout, size_t vout_n) {
    int32_t n = bp_sql_const_count();
    if (idx < 0 || idx >= n) return -1;
    const char *nm = g_sql_consts[idx].name;
    size_t len = strlen(nm);
    if (len > ncap) len = ncap;
    if (len > 0 && nbuf) memcpy(nbuf, nm, len);
    if (vout && vout_n >= 1) vout[0] = g_sql_consts[idx].val;
    return (int32_t)len;
}

int32_t bp_sql_errname(int32_t code, uint8_t *buf, size_t cap) {
    int32_t n = bp_sql_const_count();
    for (int32_t i = 0; i < n; i++) {
        if (g_sql_consts[i].val == (int64_t)code &&
            strncmp(g_sql_consts[i].name, "SQLITE_", 7) == 0 &&
            strncmp(g_sql_consts[i].name, "SQLITE_LIMIT_", 13) != 0 &&
            strncmp(g_sql_consts[i].name, "SQLITE_DBCONFIG_", 16) != 0 &&
            strncmp(g_sql_consts[i].name, "SQLITE_CREATE_", 14) != 0 &&
            strncmp(g_sql_consts[i].name, "SQLITE_DROP_", 12) != 0 &&
            strcmp(g_sql_consts[i].name, "SQLITE_DENY") != 0 &&
            strcmp(g_sql_consts[i].name, "SQLITE_IGNORE") != 0) {
            const char *nm = g_sql_consts[i].name;
            size_t len = strlen(nm);
            if (len > cap) len = cap;
            if (len > 0 && buf) memcpy(buf, nm, len);
            return (int32_t)len;
        }
    }
    return 0;
}

/* ---- Connection lifecycle ---------------------------------------------- */

uint64_t bp_sql_open(const uint8_t *path, size_t path_len, int32_t uri,
                     int32_t timeout_ms, int32_t *out_rc, size_t out_rc_n) {
    (void)out_rc_n;
    bp_sql_conn_t *c = (bp_sql_conn_t *)calloc(1, sizeof(bp_sql_conn_t));
    if (!c) {
        if (out_rc) *out_rc = SQLITE_NOMEM;
        return 0;
    }
    char *z = (char *)malloc(path_len + 1);
    if (!z) {
        free(c);
        if (out_rc) *out_rc = SQLITE_NOMEM;
        return 0;
    }
    if (path_len > 0 && path) memcpy(z, path, path_len);
    z[path_len] = '\0';

    int flags = SQLITE_OPEN_READWRITE | SQLITE_OPEN_CREATE | SQLITE_OPEN_FULLMUTEX;
    if (uri) flags |= SQLITE_OPEN_URI;

    int rc = sqlite3_open_v2(z, &c->db, flags, NULL);
    free(z);
    if (rc != SQLITE_OK) {
        if (out_rc) *out_rc = (int32_t)rc;
        if (c->db) sqlite3_close_v2(c->db);
        free(c);
        return 0;
    }
    sqlite3_busy_timeout(c->db, timeout_ms);
    sqlite3_extended_result_codes(c->db, 1);
    c->refcnt = 1;
    pthread_mutex_init(&c->mu, NULL);
    pthread_cond_init(&c->cv_to_blood, NULL);
    pthread_cond_init(&c->cv_to_c, NULL);
    if (out_rc) *out_rc = SQLITE_OK;
    return (uint64_t)(uintptr_t)c;
}

static void bp_sql_conn_ref(bp_sql_conn_t *c) {
    pthread_mutex_lock(&c->mu);
    c->refcnt += 1;
    pthread_mutex_unlock(&c->mu);
}

static void bp_sql_conn_destroy_unlocked(bp_sql_conn_t *c) {
    bp_sql_cb_t *cb = c->cbs;
    while (cb) {
        bp_sql_cb_t *nxt = cb->next;
        free(cb);
        cb = nxt;
    }
    pthread_cond_destroy(&c->cv_to_c);
    pthread_cond_destroy(&c->cv_to_blood);
    pthread_mutex_destroy(&c->mu);
    free(c->prep_sql);
    free(c->ev_buf);
    free(c->reply_buf);
    if (c->ser_buf) sqlite3_free(c->ser_buf);
    free(c);
}

static void bp_sql_conn_unref(bp_sql_conn_t *c) {
    if (!c) return;
    pthread_mutex_lock(&c->mu);
    c->refcnt -= 1;
    int dead = (c->refcnt <= 0);
    pthread_mutex_unlock(&c->mu);
    if (dead) bp_sql_conn_destroy_unlocked(c);
}

static void bp_sql_stop_worker(bp_sql_conn_t *c) {
    if (!c->worker_started) return;
    pthread_mutex_lock(&c->mu);
    if (c->in_op) {
        /* Called re-entrantly while worker is paused in a callback; defer join. */
        pthread_mutex_unlock(&c->mu);
        return;
    }
    c->op_kind = SOP_QUIT;
    c->state = 1;
    pthread_cond_signal(&c->cv_to_c);
    pthread_mutex_unlock(&c->mu);
    pthread_join(c->worker, NULL);
    c->worker_started = 0;
}

void bp_sql_close(uint64_t conn_h) {
    if (!conn_h) return;
    bp_sql_conn_t *c = (bp_sql_conn_t *)(uintptr_t)conn_h;
    bp_sql_stop_worker(c);
    if (c->db) {
        sqlite3_close_v2(c->db);
        c->db = NULL;
    }
}

void bp_sql_free(uint64_t conn_h) {
    if (!conn_h) return;
    bp_sql_conn_t *c = (bp_sql_conn_t *)(uintptr_t)conn_h;
    bp_sql_close(conn_h);
    bp_sql_conn_unref(c);
}

int32_t bp_sql_get_autocommit(uint64_t conn_h) {
    if (!conn_h) return 1;
    bp_sql_conn_t *c = (bp_sql_conn_t *)(uintptr_t)conn_h;
    if (!c->db) return 1;
    return sqlite3_get_autocommit(c->db) ? 1 : 0;
}

int64_t bp_sql_changes(uint64_t conn_h) {
    if (!conn_h) return 0;
    bp_sql_conn_t *c = (bp_sql_conn_t *)(uintptr_t)conn_h;
    return c->db ? (int64_t)sqlite3_changes64(c->db) : 0;
}

int64_t bp_sql_total_changes(uint64_t conn_h) {
    if (!conn_h) return 0;
    bp_sql_conn_t *c = (bp_sql_conn_t *)(uintptr_t)conn_h;
    return c->db ? (int64_t)sqlite3_total_changes64(c->db) : 0;
}

int64_t bp_sql_last_insert_rowid(uint64_t conn_h) {
    if (!conn_h) return 0;
    bp_sql_conn_t *c = (bp_sql_conn_t *)(uintptr_t)conn_h;
    return c->db ? (int64_t)sqlite3_last_insert_rowid(c->db) : 0;
}

void bp_sql_interrupt(uint64_t conn_h) {
    if (!conn_h) return;
    bp_sql_conn_t *c = (bp_sql_conn_t *)(uintptr_t)conn_h;
    if (c->db) sqlite3_interrupt(c->db);
}

int32_t bp_sql_err_info(uint64_t conn_h, int32_t *out_codes2, size_t out_codes_n,
                        uint8_t *msg_buf, size_t msg_cap) {
    if (out_codes2 && out_codes_n >= 2) {
        out_codes2[0] = 0;
        out_codes2[1] = 0;
    }
    if (!conn_h) return 0;
    bp_sql_conn_t *c = (bp_sql_conn_t *)(uintptr_t)conn_h;
    if (!c->db) return 0;
    if (out_codes2 && out_codes_n >= 2) {
        out_codes2[0] = (int32_t)sqlite3_errcode(c->db);
        out_codes2[1] = (int32_t)sqlite3_extended_errcode(c->db);
    }
    const char *m = sqlite3_errmsg(c->db);
    if (!m) return 0;
    size_t n = strlen(m);
    if (n > msg_cap) n = msg_cap;
    if (n > 0 && msg_buf) memcpy(msg_buf, m, n);
    return (int32_t)n;
}

int32_t bp_sql_exec_simple(uint64_t conn_h, const uint8_t *sql, size_t len) {
    if (!conn_h) return SQLITE_MISUSE;
    bp_sql_conn_t *c = (bp_sql_conn_t *)(uintptr_t)conn_h;
    if (!c->db) return SQLITE_MISUSE;
    char *z = (char *)malloc(len + 1);
    if (!z) return SQLITE_NOMEM;
    if (len > 0 && sql) memcpy(z, sql, len);
    z[len] = '\0';
    int rc = sqlite3_exec(c->db, z, NULL, NULL, NULL);
    free(z);
    return (int32_t)rc;
}

/* ---- Prepare & Step (fast direct path or callback worker path) --------- */

int32_t bp_sql_prepare_start(uint64_t conn_h, const uint8_t *sql, size_t len) {
    if (!conn_h) return SEV_DONE;
    bp_sql_conn_t *c = (bp_sql_conn_t *)(uintptr_t)conn_h;
    if (!c->db || c->in_op) {
        c->prep_out_stmt = NULL;
        c->prep_out_rc = SQLITE_MISUSE;
        c->prep_out_tail = (int64_t)len;
        return SEV_DONE;
    }
    free(c->prep_sql);
    c->prep_sql = (char *)malloc(len + 1);
    if (!c->prep_sql) {
        c->prep_out_stmt = NULL;
        c->prep_out_rc = SQLITE_NOMEM;
        c->prep_out_tail = (int64_t)len;
        return SEV_DONE;
    }
    if (len > 0 && sql) memcpy(c->prep_sql, sql, len);
    c->prep_sql[len] = '\0';
    c->prep_sql_len = len;

    if (!c->has_callbacks) {
        sqlite3_stmt *st = NULL;
        const char *tail = NULL;
        int rc = sqlite3_prepare_v2(c->db, c->prep_sql, (int)len, &st, &tail);
        c->prep_out_stmt = st;
        c->prep_out_rc = (int32_t)rc;
        c->prep_out_tail = tail ? (int64_t)(tail - c->prep_sql) : (int64_t)len;
        return SEV_DONE;
    }
    if (!bp_sql_ensure_worker(c)) {
        c->prep_out_stmt = NULL;
        c->prep_out_rc = SQLITE_NOMEM;
        return SEV_DONE;
    }
    pthread_mutex_lock(&c->mu);
    c->in_op = 1;
    c->op_kind = SOP_PREPARE;
    c->state = 1;
    pthread_cond_signal(&c->cv_to_c);
    pthread_mutex_unlock(&c->mu);
    int32_t ev = bp_sql_wait_worker(c);
    if (ev == SEV_DONE) {
        pthread_mutex_lock(&c->mu);
        c->in_op = 0;
        pthread_mutex_unlock(&c->mu);
    }
    return ev;
}

uint64_t bp_sql_prepare_finish(uint64_t conn_h, int32_t *out_rc, size_t out_rc_n,
                               int64_t *out_tail, size_t out_tail_n) {
    (void)out_rc_n; (void)out_tail_n;
    if (!conn_h) return 0;
    bp_sql_conn_t *c = (bp_sql_conn_t *)(uintptr_t)conn_h;
    if (out_rc) *out_rc = c->prep_out_rc;
    if (out_tail) *out_tail = c->prep_out_tail;
    sqlite3_stmt *st = c->prep_out_stmt;
    c->prep_out_stmt = NULL;
    if (!st) return 0;
    bp_sql_stmt_t *wrap = (bp_sql_stmt_t *)calloc(1, sizeof(bp_sql_stmt_t));
    if (!wrap) {
        sqlite3_finalize(st);
        if (out_rc) *out_rc = SQLITE_NOMEM;
        return 0;
    }
    bp_sql_conn_ref(c);
    wrap->conn = c;
    wrap->stmt = st;
    return (uint64_t)(uintptr_t)wrap;
}

int32_t bp_sql_step_start(uint64_t stmt_h) {
    if (!stmt_h) return SEV_DONE;
    bp_sql_stmt_t *s = (bp_sql_stmt_t *)(uintptr_t)stmt_h;
    bp_sql_conn_t *c = s->conn;
    if (!c->db || c->in_op) {
        c->step_out_rc = SQLITE_MISUSE;
        return SEV_DONE;
    }
    if (!c->has_callbacks) {
        c->step_out_rc = (int32_t)sqlite3_step(s->stmt);
        return SEV_DONE;
    }
    if (!bp_sql_ensure_worker(c)) {
        c->step_out_rc = SQLITE_NOMEM;
        return SEV_DONE;
    }
    pthread_mutex_lock(&c->mu);
    c->in_op = 1;
    c->step_stmt = s->stmt;
    c->op_kind = SOP_STEP;
    c->state = 1;
    pthread_cond_signal(&c->cv_to_c);
    pthread_mutex_unlock(&c->mu);
    int32_t ev = bp_sql_wait_worker(c);
    if (ev == SEV_DONE) {
        pthread_mutex_lock(&c->mu);
        c->in_op = 0;
        pthread_mutex_unlock(&c->mu);
    }
    return ev;
}

int32_t bp_sql_op_continue(uint64_t conn_h) {
    if (!conn_h) return SEV_DONE;
    bp_sql_conn_t *c = (bp_sql_conn_t *)(uintptr_t)conn_h;
    pthread_mutex_lock(&c->mu);
    c->state = 3; /* reply_ready */
    pthread_cond_signal(&c->cv_to_c);
    pthread_mutex_unlock(&c->mu);
    int32_t ev = bp_sql_wait_worker(c);
    if (ev == SEV_DONE) {
        pthread_mutex_lock(&c->mu);
        c->in_op = 0;
        pthread_mutex_unlock(&c->mu);
    }
    return ev;
}

int32_t bp_sql_step_result(uint64_t conn_h) {
    if (!conn_h) return SQLITE_MISUSE;
    bp_sql_conn_t *c = (bp_sql_conn_t *)(uintptr_t)conn_h;
    return c->step_out_rc;
}

uint64_t bp_sql_ev_len(uint64_t conn_h) {
    if (!conn_h) return 0;
    bp_sql_conn_t *c = (bp_sql_conn_t *)(uintptr_t)conn_h;
    return (uint64_t)c->ev_len;
}

void bp_sql_copy_ev(uint64_t conn_h, uint8_t *dst, size_t len) {
    if (!conn_h || !dst || len == 0) return;
    bp_sql_conn_t *c = (bp_sql_conn_t *)(uintptr_t)conn_h;
    size_t n = (len < c->ev_len) ? len : c->ev_len;
    if (n > 0 && c->ev_buf) memcpy(dst, c->ev_buf, n);
}

void bp_sql_set_reply(uint64_t conn_h, int32_t tag, int64_t i64, double f64,
                      const uint8_t *bytes, size_t len) {
    if (!conn_h) return;
    bp_sql_conn_t *c = (bp_sql_conn_t *)(uintptr_t)conn_h;
    c->reply_tag = tag;
    c->reply_i64 = i64;
    c->reply_f64 = f64;
    c->reply_len = 0;
    if (len > 0 && bytes) {
        if (len == SIZE_MAX) {
            c->reply_tag = SVAL_ERROR;
            return;
        }
        if (len + 1 > c->reply_cap) {
            uint8_t *p = (uint8_t *)realloc(c->reply_buf, len + 1);
            if (!p) {
                c->reply_tag = SVAL_ERROR;
                return;
            }
            c->reply_buf = p;
            c->reply_cap = len + 1;
        }
        memcpy(c->reply_buf, bytes, len);
        c->reply_buf[len] = '\0';
        c->reply_len = len;
    }
}

/* ---- Statement bindings & column readers ------------------------------- */

void bp_sql_stmt_finalize(uint64_t stmt_h) {
    if (!stmt_h) return;
    bp_sql_stmt_t *s = (bp_sql_stmt_t *)(uintptr_t)stmt_h;
    bp_sql_conn_t *c = s->conn;
    if (s->stmt) sqlite3_finalize(s->stmt);
    free(s);
    bp_sql_conn_unref(c);
}

int32_t bp_sql_stmt_reset(uint64_t stmt_h) {
    if (!stmt_h) return SQLITE_MISUSE;
    bp_sql_stmt_t *s = (bp_sql_stmt_t *)(uintptr_t)stmt_h;
    return (int32_t)sqlite3_reset(s->stmt);
}

int32_t bp_sql_stmt_readonly(uint64_t stmt_h) {
    if (!stmt_h) return 1;
    bp_sql_stmt_t *s = (bp_sql_stmt_t *)(uintptr_t)stmt_h;
    return sqlite3_stmt_readonly(s->stmt) ? 1 : 0;
}

int32_t bp_sql_bind_count(uint64_t stmt_h) {
    if (!stmt_h) return 0;
    bp_sql_stmt_t *s = (bp_sql_stmt_t *)(uintptr_t)stmt_h;
    return (int32_t)sqlite3_bind_parameter_count(s->stmt);
}

int32_t bp_sql_bind_name(uint64_t stmt_h, int32_t idx, uint8_t *buf, size_t cap) {
    if (!stmt_h) return -1;
    bp_sql_stmt_t *s = (bp_sql_stmt_t *)(uintptr_t)stmt_h;
    const char *nm = sqlite3_bind_parameter_name(s->stmt, idx);
    if (!nm) return -1;
    size_t n = strlen(nm);
    if (n > cap) n = cap;
    if (n > 0 && buf) memcpy(buf, nm, n);
    return (int32_t)n;
}

int32_t bp_sql_bind_null(uint64_t stmt_h, int32_t idx) {
    bp_sql_stmt_t *s = (bp_sql_stmt_t *)(uintptr_t)stmt_h;
    return (int32_t)sqlite3_bind_null(s->stmt, idx);
}

int32_t bp_sql_bind_i64(uint64_t stmt_h, int32_t idx, int64_t v) {
    bp_sql_stmt_t *s = (bp_sql_stmt_t *)(uintptr_t)stmt_h;
    return (int32_t)sqlite3_bind_int64(s->stmt, idx, (sqlite3_int64)v);
}

int32_t bp_sql_bind_f64(uint64_t stmt_h, int32_t idx, double v) {
    bp_sql_stmt_t *s = (bp_sql_stmt_t *)(uintptr_t)stmt_h;
    return (int32_t)sqlite3_bind_double(s->stmt, idx, v);
}

int32_t bp_sql_bind_text(uint64_t stmt_h, int32_t idx, const uint8_t *p,
                         size_t len) {
    bp_sql_stmt_t *s = (bp_sql_stmt_t *)(uintptr_t)stmt_h;
    return (int32_t)sqlite3_bind_text64(s->stmt, idx,
        p ? (const char *)p : "", (sqlite3_uint64)len,
        SQLITE_TRANSIENT, SQLITE_UTF8);
}

int32_t bp_sql_bind_blob(uint64_t stmt_h, int32_t idx, const uint8_t *p,
                         size_t len) {
    bp_sql_stmt_t *s = (bp_sql_stmt_t *)(uintptr_t)stmt_h;
    return (int32_t)sqlite3_bind_blob64(s->stmt, idx,
        p ? (const void *)p : (const void *)"", (sqlite3_uint64)len,
        SQLITE_TRANSIENT);
}

int32_t bp_sql_col_count(uint64_t stmt_h) {
    if (!stmt_h) return 0;
    bp_sql_stmt_t *s = (bp_sql_stmt_t *)(uintptr_t)stmt_h;
    return (int32_t)sqlite3_column_count(s->stmt);
}

int32_t bp_sql_col_name(uint64_t stmt_h, int32_t i, uint8_t *buf, size_t cap) {
    if (!stmt_h) return -1;
    bp_sql_stmt_t *s = (bp_sql_stmt_t *)(uintptr_t)stmt_h;
    const char *nm = sqlite3_column_name(s->stmt, i);
    if (!nm) return -1;
    size_t n = strlen(nm);
    if (n > cap) n = cap;
    if (n > 0 && buf) memcpy(buf, nm, n);
    return (int32_t)n;
}

int32_t bp_sql_col_decltype(uint64_t stmt_h, int32_t i, uint8_t *buf,
                            size_t cap) {
    if (!stmt_h) return -1;
    bp_sql_stmt_t *s = (bp_sql_stmt_t *)(uintptr_t)stmt_h;
    const char *dt = sqlite3_column_decltype(s->stmt, i);
    if (!dt) return -1;
    size_t n = strlen(dt);
    if (n > cap) n = cap;
    if (n > 0 && buf) memcpy(buf, dt, n);
    return (int32_t)n;
}

int32_t bp_sql_col_type(uint64_t stmt_h, int32_t i) {
    bp_sql_stmt_t *s = (bp_sql_stmt_t *)(uintptr_t)stmt_h;
    return (int32_t)sqlite3_column_type(s->stmt, i);
}

int64_t bp_sql_col_i64(uint64_t stmt_h, int32_t i) {
    bp_sql_stmt_t *s = (bp_sql_stmt_t *)(uintptr_t)stmt_h;
    return (int64_t)sqlite3_column_int64(s->stmt, i);
}

double bp_sql_col_f64(uint64_t stmt_h, int32_t i) {
    bp_sql_stmt_t *s = (bp_sql_stmt_t *)(uintptr_t)stmt_h;
    return sqlite3_column_double(s->stmt, i);
}

int32_t bp_sql_col_bytes_len(uint64_t stmt_h, int32_t i) {
    bp_sql_stmt_t *s = (bp_sql_stmt_t *)(uintptr_t)stmt_h;
    return (int32_t)sqlite3_column_bytes(s->stmt, i);
}

void bp_sql_col_copy_bytes(uint64_t stmt_h, int32_t i, uint8_t *dst,
                           size_t cap) {
    bp_sql_stmt_t *s = (bp_sql_stmt_t *)(uintptr_t)stmt_h;
    const void *p = sqlite3_column_blob(s->stmt, i);
    int n = sqlite3_column_bytes(s->stmt, i);
    if (n <= 0 || !p || !dst) return;
    size_t cpy = ((size_t)n < cap) ? (size_t)n : cap;
    memcpy(dst, p, cpy);
}

/* ---- Callback registration --------------------------------------------- */

static bp_sql_cb_t *bp_sql_add_cb(bp_sql_conn_t *c, int32_t cb_id) {
    bp_sql_cb_t *cb = (bp_sql_cb_t *)calloc(1, sizeof(bp_sql_cb_t));
    if (!cb) return NULL;
    cb->conn = c;
    cb->cb_id = cb_id;
    cb->next = c->cbs;
    c->cbs = cb;
    return cb;
}

int32_t bp_sql_create_func(uint64_t conn_h, const uint8_t *name, size_t nlen,
                           int32_t nargs, int32_t det, int32_t cb_id,
                           int32_t kind) {
    /* kind: 0=remove, 1=scalar, 2=aggregate, 3=window */
    if (!conn_h) return SQLITE_MISUSE;
    bp_sql_conn_t *c = (bp_sql_conn_t *)(uintptr_t)conn_h;
    if (!c->db) return SQLITE_MISUSE;
    char *z = (char *)malloc(nlen + 1);
    if (!z) return SQLITE_NOMEM;
    if (nlen > 0 && name) memcpy(z, name, nlen);
    z[nlen] = '\0';

    int enc = SQLITE_UTF8;
    if (det) enc |= SQLITE_DETERMINISTIC;

    int rc = SQLITE_OK;
    if (kind == 0) {
        rc = sqlite3_create_function_v2(c->db, z, nargs, enc, NULL,
            NULL, NULL, NULL, NULL);
    } else {
        bp_sql_cb_t *cb = bp_sql_add_cb(c, cb_id);
        if (!cb) { free(z); return SQLITE_NOMEM; }
        c->has_callbacks += 1;
        if (kind == 1) {
            rc = sqlite3_create_function_v2(c->db, z, nargs, enc, cb,
                cb_sql_func, NULL, NULL, NULL);
        } else if (kind == 2) {
            rc = sqlite3_create_function_v2(c->db, z, nargs, enc, cb,
                NULL, cb_sql_agg_step, cb_sql_agg_final, NULL);
        } else {
            rc = sqlite3_create_window_function(c->db, z, nargs, enc, cb,
                cb_sql_agg_step, cb_sql_agg_final,
                cb_sql_win_value, cb_sql_win_inverse, NULL);
        }
    }
    free(z);
    return (int32_t)rc;
}

int32_t bp_sql_create_collation(uint64_t conn_h, const uint8_t *name,
                                size_t nlen, int32_t cb_id, int32_t enable) {
    if (!conn_h) return SQLITE_MISUSE;
    bp_sql_conn_t *c = (bp_sql_conn_t *)(uintptr_t)conn_h;
    if (!c->db) return SQLITE_MISUSE;
    char *z = (char *)malloc(nlen + 1);
    if (!z) return SQLITE_NOMEM;
    if (nlen > 0 && name) memcpy(z, name, nlen);
    z[nlen] = '\0';
    int rc;
    if (!enable) {
        rc = sqlite3_create_collation_v2(c->db, z, SQLITE_UTF8, NULL, NULL, NULL);
    } else {
        bp_sql_cb_t *cb = bp_sql_add_cb(c, cb_id);
        if (!cb) { free(z); return SQLITE_NOMEM; }
        c->has_callbacks += 1;
        rc = sqlite3_create_collation_v2(c->db, z, SQLITE_UTF8, cb,
            cb_sql_collation, NULL);
    }
    free(z);
    return (int32_t)rc;
}

void bp_sql_set_trace(uint64_t conn_h, int32_t enable) {
    if (!conn_h) return;
    bp_sql_conn_t *c = (bp_sql_conn_t *)(uintptr_t)conn_h;
    if (!c->db) return;
    if (enable) {
        c->has_callbacks += 1;
        sqlite3_trace_v2(c->db, SQLITE_TRACE_STMT, cb_sql_trace, c);
    } else {
        sqlite3_trace_v2(c->db, 0, NULL, NULL);
    }
}

int32_t bp_sql_set_authorizer(uint64_t conn_h, int32_t enable) {
    if (!conn_h) return SQLITE_MISUSE;
    bp_sql_conn_t *c = (bp_sql_conn_t *)(uintptr_t)conn_h;
    if (!c->db) return SQLITE_MISUSE;
    if (enable) {
        c->has_callbacks += 1;
        return (int32_t)sqlite3_set_authorizer(c->db, cb_sql_authorizer, c);
    }
    return (int32_t)sqlite3_set_authorizer(c->db, NULL, NULL);
}

void bp_sql_set_progress(uint64_t conn_h, int32_t n) {
    if (!conn_h) return;
    bp_sql_conn_t *c = (bp_sql_conn_t *)(uintptr_t)conn_h;
    if (!c->db) return;
    if (n > 0) {
        c->has_callbacks += 1;
        sqlite3_progress_handler(c->db, n, cb_sql_progress, c);
    } else {
        sqlite3_progress_handler(c->db, 0, NULL, NULL);
    }
}

/* ---- Blob I/O, Backup, Serialize, Limits, Config ----------------------- */

uint64_t bp_sql_blob_open(uint64_t conn_h, const uint8_t *db, size_t db_len,
                          const uint8_t *tbl, size_t tbl_len,
                          const uint8_t *col, size_t col_len,
                          int64_t rowid, int32_t readonly,
                          int32_t *out_rc, size_t out_rc_n) {
    (void)out_rc_n;
    if (!conn_h) { if (out_rc) *out_rc = SQLITE_MISUSE; return 0; }
    bp_sql_conn_t *c = (bp_sql_conn_t *)(uintptr_t)conn_h;
    if (!c->db) { if (out_rc) *out_rc = SQLITE_MISUSE; return 0; }
    char *zdb = (char *)malloc(db_len + 1);
    char *ztbl = (char *)malloc(tbl_len + 1);
    char *zcol = (char *)malloc(col_len + 1);
    if (!zdb || !ztbl || !zcol) {
        free(zdb); free(ztbl); free(zcol);
        if (out_rc) *out_rc = SQLITE_NOMEM;
        return 0;
    }
    if (db_len > 0 && db) memcpy(zdb, db, db_len);
    zdb[db_len] = '\0';
    if (tbl_len > 0 && tbl) memcpy(ztbl, tbl, tbl_len);
    ztbl[tbl_len] = '\0';
    if (col_len > 0 && col) memcpy(zcol, col, col_len);
    zcol[col_len] = '\0';

    sqlite3_blob *bl = NULL;
    int rc = sqlite3_blob_open(c->db, zdb, ztbl, zcol, (sqlite3_int64)rowid,
        readonly ? 0 : 1, &bl);
    free(zdb); free(ztbl); free(zcol);
    if (out_rc) *out_rc = (int32_t)rc;
    if (rc != SQLITE_OK || !bl) return 0;

    bp_sql_blob_t *wrap = (bp_sql_blob_t *)calloc(1, sizeof(bp_sql_blob_t));
    if (!wrap) {
        sqlite3_blob_close(bl);
        if (out_rc) *out_rc = SQLITE_NOMEM;
        return 0;
    }
    bp_sql_conn_ref(c);
    wrap->conn = c;
    wrap->blob = bl;
    return (uint64_t)(uintptr_t)wrap;
}

int32_t bp_sql_blob_close(uint64_t bh) {
    if (!bh) return SQLITE_OK;
    bp_sql_blob_t *b = (bp_sql_blob_t *)(uintptr_t)bh;
    if (b->closed || !b->blob) return SQLITE_OK;
    b->closed = 1;
    int rc = sqlite3_blob_close(b->blob);
    b->blob = NULL;
    return (int32_t)rc;
}

void bp_sql_blob_free(uint64_t bh) {
    if (!bh) return;
    bp_sql_blob_t *b = (bp_sql_blob_t *)(uintptr_t)bh;
    bp_sql_conn_t *c = b->conn;
    bp_sql_blob_close(bh);
    free(b);
    bp_sql_conn_unref(c);
}

int32_t bp_sql_blob_bytes(uint64_t bh) {
    if (!bh) return -1;
    bp_sql_blob_t *b = (bp_sql_blob_t *)(uintptr_t)bh;
    if (b->closed || !b->blob) return -1;
    return (int32_t)sqlite3_blob_bytes(b->blob);
}

int32_t bp_sql_blob_read(uint64_t bh, int32_t off, uint8_t *dst, size_t len) {
    if (!bh) return SQLITE_MISUSE;
    bp_sql_blob_t *b = (bp_sql_blob_t *)(uintptr_t)bh;
    if (b->closed || !b->blob) return SQLITE_MISUSE;
    return (int32_t)sqlite3_blob_read(b->blob, dst, (int)len, off);
}

int32_t bp_sql_blob_write(uint64_t bh, int32_t off, const uint8_t *src,
                          size_t len) {
    if (!bh) return SQLITE_MISUSE;
    bp_sql_blob_t *b = (bp_sql_blob_t *)(uintptr_t)bh;
    if (b->closed || !b->blob) return SQLITE_MISUSE;
    return (int32_t)sqlite3_blob_write(b->blob, src, (int)len, off);
}

uint64_t bp_sql_backup_init(uint64_t dst_h, const uint8_t *dnm, size_t dlen,
                            uint64_t src_h, const uint8_t *snm, size_t slen) {
    if (!dst_h || !src_h) return 0;
    bp_sql_conn_t *dc = (bp_sql_conn_t *)(uintptr_t)dst_h;
    bp_sql_conn_t *sc = (bp_sql_conn_t *)(uintptr_t)src_h;
    if (!dc->db || !sc->db) return 0;
    char *zd = (char *)malloc(dlen + 1);
    char *zs = (char *)malloc(slen + 1);
    if (!zd || !zs) { free(zd); free(zs); return 0; }
    if (dlen > 0 && dnm) memcpy(zd, dnm, dlen);
    zd[dlen] = '\0';
    if (slen > 0 && snm) memcpy(zs, snm, slen);
    zs[slen] = '\0';
    sqlite3_backup *bk = sqlite3_backup_init(dc->db, zd, sc->db, zs);
    free(zd); free(zs);
    if (!bk) return 0;
    bp_sql_backup_t *wrap = (bp_sql_backup_t *)calloc(1, sizeof(bp_sql_backup_t));
    if (!wrap) { sqlite3_backup_finish(bk); return 0; }
    wrap->bk = bk;
    return (uint64_t)(uintptr_t)wrap;
}

int32_t bp_sql_backup_step(uint64_t bkh, int32_t pages,
                           int32_t *out2, size_t out2_n) {
    if (!bkh) return SQLITE_MISUSE;
    bp_sql_backup_t *b = (bp_sql_backup_t *)(uintptr_t)bkh;
    int rc = sqlite3_backup_step(b->bk, pages);
    if (out2 && out2_n >= 2) {
        out2[0] = (int32_t)sqlite3_backup_remaining(b->bk);
        out2[1] = (int32_t)sqlite3_backup_pagecount(b->bk);
    }
    return (int32_t)rc;
}

int32_t bp_sql_backup_finish(uint64_t bkh) {
    if (!bkh) return SQLITE_OK;
    bp_sql_backup_t *b = (bp_sql_backup_t *)(uintptr_t)bkh;
    int rc = b->bk ? sqlite3_backup_finish(b->bk) : SQLITE_OK;
    free(b);
    return (int32_t)rc;
}

int64_t bp_sql_serialize(uint64_t conn_h, const uint8_t *name, size_t nlen) {
    if (!conn_h) return -1;
    bp_sql_conn_t *c = (bp_sql_conn_t *)(uintptr_t)conn_h;
    if (!c->db) return -1;
    if (c->ser_buf) { sqlite3_free(c->ser_buf); c->ser_buf = NULL; c->ser_len = 0; }
    char *z = (char *)malloc(nlen + 1);
    if (!z) return -1;
    if (nlen > 0 && name) memcpy(z, name, nlen);
    z[nlen] = '\0';
    sqlite3_int64 sz = 0;
    unsigned char *p = sqlite3_serialize(c->db, z, &sz, 0);
    free(z);
    if (!p) return -1;
    c->ser_buf = (uint8_t *)p;
    c->ser_len = (size_t)sz;
    return (int64_t)sz;
}

void bp_sql_copy_serialized(uint64_t conn_h, uint8_t *dst, size_t len) {
    if (!conn_h || !dst) return;
    bp_sql_conn_t *c = (bp_sql_conn_t *)(uintptr_t)conn_h;
    size_t n = (len < c->ser_len) ? len : c->ser_len;
    if (n > 0 && c->ser_buf) memcpy(dst, c->ser_buf, n);
    if (c->ser_buf) { sqlite3_free(c->ser_buf); c->ser_buf = NULL; c->ser_len = 0; }
}

int32_t bp_sql_deserialize(uint64_t conn_h, const uint8_t *name, size_t nlen,
                           const uint8_t *data, size_t dlen) {
    if (!conn_h) return SQLITE_MISUSE;
    bp_sql_conn_t *c = (bp_sql_conn_t *)(uintptr_t)conn_h;
    if (!c->db) return SQLITE_MISUSE;
    unsigned char *buf = (unsigned char *)sqlite3_malloc64(dlen ? dlen : 1);
    if (!buf) return SQLITE_NOMEM;
    if (dlen > 0 && data) memcpy(buf, data, dlen);
    char *z = (char *)malloc(nlen + 1);
    if (!z) { sqlite3_free(buf); return SQLITE_NOMEM; }
    if (nlen > 0 && name) memcpy(z, name, nlen);
    z[nlen] = '\0';
    int rc = sqlite3_deserialize(c->db, z, buf, (sqlite3_int64)dlen,
        (sqlite3_int64)dlen,
        SQLITE_DESERIALIZE_FREEONCLOSE | SQLITE_DESERIALIZE_RESIZEABLE);
    free(z);
    return (int32_t)rc;
}

int32_t bp_sql_limit(uint64_t conn_h, int32_t id, int32_t val) {
    if (!conn_h) return -1;
    bp_sql_conn_t *c = (bp_sql_conn_t *)(uintptr_t)conn_h;
    if (!c->db) return -1;
    return (int32_t)sqlite3_limit(c->db, id, val);
}

static int bp_sql_dbconfig_allowed(int32_t op) {
    switch (op) {
#ifdef SQLITE_DBCONFIG_ENABLE_FKEY
        case SQLITE_DBCONFIG_ENABLE_FKEY:
#endif
#ifdef SQLITE_DBCONFIG_ENABLE_TRIGGER
        case SQLITE_DBCONFIG_ENABLE_TRIGGER:
#endif
#ifdef SQLITE_DBCONFIG_ENABLE_FTS3_TOKENIZER
        case SQLITE_DBCONFIG_ENABLE_FTS3_TOKENIZER:
#endif
#ifdef SQLITE_DBCONFIG_ENABLE_LOAD_EXTENSION
        case SQLITE_DBCONFIG_ENABLE_LOAD_EXTENSION:
#endif
#ifdef SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE
        case SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE:
#endif
#ifdef SQLITE_DBCONFIG_ENABLE_QPSG
        case SQLITE_DBCONFIG_ENABLE_QPSG:
#endif
#ifdef SQLITE_DBCONFIG_TRIGGER_EQP
        case SQLITE_DBCONFIG_TRIGGER_EQP:
#endif
#ifdef SQLITE_DBCONFIG_RESET_DATABASE
        case SQLITE_DBCONFIG_RESET_DATABASE:
#endif
#ifdef SQLITE_DBCONFIG_DEFENSIVE
        case SQLITE_DBCONFIG_DEFENSIVE:
#endif
#ifdef SQLITE_DBCONFIG_WRITABLE_SCHEMA
        case SQLITE_DBCONFIG_WRITABLE_SCHEMA:
#endif
#ifdef SQLITE_DBCONFIG_LEGACY_ALTER_TABLE
        case SQLITE_DBCONFIG_LEGACY_ALTER_TABLE:
#endif
#ifdef SQLITE_DBCONFIG_DQS_DML
        case SQLITE_DBCONFIG_DQS_DML:
#endif
#ifdef SQLITE_DBCONFIG_DQS_DDL
        case SQLITE_DBCONFIG_DQS_DDL:
#endif
#ifdef SQLITE_DBCONFIG_ENABLE_VIEW
        case SQLITE_DBCONFIG_ENABLE_VIEW:
#endif
#ifdef SQLITE_DBCONFIG_LEGACY_FILE_FORMAT
        case SQLITE_DBCONFIG_LEGACY_FILE_FORMAT:
#endif
#ifdef SQLITE_DBCONFIG_TRUSTED_SCHEMA
        case SQLITE_DBCONFIG_TRUSTED_SCHEMA:
#endif
#ifdef SQLITE_DBCONFIG_STMT_SCANSTATUS
        case SQLITE_DBCONFIG_STMT_SCANSTATUS:
#endif
#ifdef SQLITE_DBCONFIG_REVERSE_SCANORDER
        case SQLITE_DBCONFIG_REVERSE_SCANORDER:
#endif
            return 1;
        default:
            return 0;
    }
}

int32_t bp_sql_dbconfig(uint64_t conn_h, int32_t op, int32_t val,
                        int32_t *out_cur, size_t out_cur_n) {
    (void)out_cur_n;
    if (!conn_h) return SQLITE_MISUSE;
    if (!bp_sql_dbconfig_allowed(op)) return SQLITE_MISUSE;
    bp_sql_conn_t *c = (bp_sql_conn_t *)(uintptr_t)conn_h;
    if (!c->db) return SQLITE_MISUSE;
    int cur = 0;
    int rc = sqlite3_db_config(c->db, op, val, &cur);
    if (out_cur) *out_cur = (int32_t)cur;
    return (int32_t)rc;
}
