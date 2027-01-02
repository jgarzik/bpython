#include <expat_config.h>
#include <expat.h>
#include <math.h>
#include <limits.h>
#include <pthread.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

/* Event kinds returned by bp_expat_parse_start / bp_expat_parse_continue */
#define EV_DONE                   0
#define EV_START_ELEMENT          1
#define EV_END_ELEMENT            2
#define EV_PROCESSING_INSTRUCTION 3
#define EV_CHARACTER_DATA         4
#define EV_UNPARSED_ENTITY_DECL   5
#define EV_NOTATION_DECL          6
#define EV_START_NAMESPACE_DECL   7
#define EV_END_NAMESPACE_DECL     8
#define EV_COMMENT                9
#define EV_START_CDATA            10
#define EV_END_CDATA              11
#define EV_DEFAULT                12
#define EV_DEFAULT_EXPAND         13
#define EV_NOT_STANDALONE         14
#define EV_EXTERNAL_ENTITY_REF    15
#define EV_START_DOCTYPE_DECL     16
#define EV_END_DOCTYPE_DECL       17
#define EV_ENTITY_DECL            18
#define EV_XML_DECL               19
#define EV_ELEMENT_DECL           20
#define EV_ATTLIST_DECL           21
#define EV_SKIPPED_ENTITY         22
#define EV_UNKNOWN_ENCODING       23

#define HBIT(k) (1u << ((k) - 1))
#define HBIT_DEFAULT_PREFER_EXPAND (1u << 31)

typedef struct {
    XML_Parser parser;
    pthread_mutex_t mu;
    pthread_cond_t cv_to_blood;
    pthread_cond_t cv_to_c;
    pthread_t worker;
    int worker_active;

    uint32_t handler_mask;
    uint32_t applied_mask;

    /* Feed buffer for current Parse() call */
    uint8_t *feed_buf;
    size_t feed_len;
    int feed_final;

    /* Handshake state */
    int state; /* 0=idle, 1=c_running, 2=ev_ready, 3=reply_ready, 4=done */
    int32_t ev_kind;
    int32_t parse_status; /* 1=ok, 0=expat error, -2=OOM, -3=pthread error */
    int32_t reply_int;
    int32_t reply_abort;
    int aborted;
    int ev_oom;
    int reparse_deferral;

    int32_t enc_map[256];

    /* Serialized event payload */
    uint8_t *ev_buf;
    size_t ev_cap;
    size_t ev_len;
} bp_expat_ctx_t;

/* ---- Event buffer serialization helpers -------------------------------- */

static int ev_reserve(bp_expat_ctx_t *ctx, size_t more) {
    if (ctx->ev_oom) return 0;
    if (more > SIZE_MAX - ctx->ev_len) { ctx->ev_oom = 1; return 0; }
    size_t need = ctx->ev_len + more;
    if (need <= ctx->ev_cap) return 1;
    size_t ncap = ctx->ev_cap ? ctx->ev_cap : 1024;
    while (ncap < need) {
        if (ncap > SIZE_MAX / 2) { ncap = need; break; }
        ncap *= 2;
    }
    uint8_t *p = (uint8_t *)realloc(ctx->ev_buf, ncap);
    if (!p) { ctx->ev_oom = 1; return 0; }
    ctx->ev_buf = p;
    ctx->ev_cap = ncap;
    return 1;
}

static void ev_reset(bp_expat_ctx_t *ctx) {
    ctx->ev_len = 0;
}

static void ev_put_i32(bp_expat_ctx_t *ctx, int32_t v) {
    if (!ev_reserve(ctx, 4)) return;
    uint32_t u = (uint32_t)v;
    ctx->ev_buf[ctx->ev_len++] = (uint8_t)(u & 0xFF);
    ctx->ev_buf[ctx->ev_len++] = (uint8_t)((u >> 8) & 0xFF);
    ctx->ev_buf[ctx->ev_len++] = (uint8_t)((u >> 16) & 0xFF);
    ctx->ev_buf[ctx->ev_len++] = (uint8_t)((u >> 24) & 0xFF);
}

static void ev_put_strn(bp_expat_ctx_t *ctx, const char *s, size_t len) {
    if (s == NULL) {
        ev_put_i32(ctx, -1);
        return;
    }
    if (len > (size_t)INT32_MAX) { ctx->ev_oom = 1; return; }
    if (!ev_reserve(ctx, 4 + len)) return;
    uint32_t u = (uint32_t)len;
    ctx->ev_buf[ctx->ev_len++] = (uint8_t)(u & 0xFF);
    ctx->ev_buf[ctx->ev_len++] = (uint8_t)((u >> 8) & 0xFF);
    ctx->ev_buf[ctx->ev_len++] = (uint8_t)((u >> 16) & 0xFF);
    ctx->ev_buf[ctx->ev_len++] = (uint8_t)((u >> 24) & 0xFF);
    if (len > 0) {
        memcpy(ctx->ev_buf + ctx->ev_len, s, len);
        ctx->ev_len += len;
    }
}

static void ev_put_cstr(bp_expat_ctx_t *ctx, const char *s) {
    if (s == NULL) {
        ev_put_i32(ctx, -1);
        return;
    }
    ev_put_strn(ctx, s, strlen(s));
}

static void ev_put_model_depth(bp_expat_ctx_t *ctx, const XML_Content *m,
                               int depth) {
    if (!m || depth > 200) {
        ev_put_i32(ctx, 0);
        ev_put_i32(ctx, 0);
        ev_put_cstr(ctx, NULL);
        ev_put_i32(ctx, 0);
        return;
    }
    ev_put_i32(ctx, (int32_t)m->type);
    ev_put_i32(ctx, (int32_t)m->quant);
    ev_put_cstr(ctx, m->name);
    ev_put_i32(ctx, (int32_t)m->numchildren);
    for (unsigned int i = 0; i < m->numchildren; i++) {
        ev_put_model_depth(ctx, &m->children[i], depth + 1);
    }
}

static void ev_put_model(bp_expat_ctx_t *ctx, const XML_Content *m) {
    ev_put_model_depth(ctx, m, 0);
}

/* Forward declaration */
static void bp_expat_sync_handlers(bp_expat_ctx_t *ctx, uint32_t mask);

/* Pauses the C worker thread, delivers `ev_kind` to Blood, and waits for
 * Blood's reply. Returns reply_int (or sets ctx->aborted if Blood aborted). */
static int32_t bp_expat_yield(bp_expat_ctx_t *ctx, int32_t ev_kind) {
    if (ctx->ev_oom) {
        ctx->aborted = 1;
        XML_StopParser(ctx->parser, XML_FALSE);
        return 0;
    }
    pthread_mutex_lock(&ctx->mu);
    if (ctx->reply_abort) {
        pthread_mutex_unlock(&ctx->mu);
        ctx->aborted = 1;
        XML_StopParser(ctx->parser, XML_FALSE);
        return 0;
    }
    ctx->ev_kind = ev_kind;
    ctx->state = 2; /* ev_ready */
    pthread_cond_signal(&ctx->cv_to_blood);
    while (ctx->state == 2) {
        pthread_cond_wait(&ctx->cv_to_c, &ctx->mu);
    }
    int32_t r = ctx->reply_int;
    int abort = ctx->reply_abort;
    uint32_t new_mask = ctx->handler_mask;
    ctx->state = 1; /* c_running */
    pthread_mutex_unlock(&ctx->mu);

    if (abort) {
        ctx->aborted = 1;
        XML_StopParser(ctx->parser, XML_FALSE);
        return 0;
    }
    if (new_mask != ctx->applied_mask) {
        bp_expat_sync_handlers(ctx, new_mask);
    }
    return r;
}

/* ---- libexpat C callbacks ---------------------------------------------- */

static void XMLCALL cb_start_element(void *ud, const XML_Char *name,
                                     const XML_Char **atts) {
    bp_expat_ctx_t *ctx = (bp_expat_ctx_t *)ud;
    if (ctx->aborted) return;
    ev_reset(ctx);
    ev_put_cstr(ctx, name);
    int total = 0;
    if (atts) {
        while (atts[total] != NULL) total += 2;
    }
    int spec = XML_GetSpecifiedAttributeCount(ctx->parser);
    if (spec < 0 || spec > total) spec = total;
    ev_put_i32(ctx, (int32_t)(total / 2));
    ev_put_i32(ctx, (int32_t)(spec / 2));
    for (int i = 0; i < total; i++) {
        ev_put_cstr(ctx, atts[i]);
    }
    bp_expat_yield(ctx, EV_START_ELEMENT);
}

static void XMLCALL cb_end_element(void *ud, const XML_Char *name) {
    bp_expat_ctx_t *ctx = (bp_expat_ctx_t *)ud;
    if (ctx->aborted) return;
    ev_reset(ctx);
    ev_put_cstr(ctx, name);
    bp_expat_yield(ctx, EV_END_ELEMENT);
}

static void XMLCALL cb_pi(void *ud, const XML_Char *target,
                          const XML_Char *data) {
    bp_expat_ctx_t *ctx = (bp_expat_ctx_t *)ud;
    if (ctx->aborted) return;
    ev_reset(ctx);
    ev_put_cstr(ctx, target);
    ev_put_cstr(ctx, data);
    bp_expat_yield(ctx, EV_PROCESSING_INSTRUCTION);
}

static void XMLCALL cb_char_data(void *ud, const XML_Char *s, int len) {
    bp_expat_ctx_t *ctx = (bp_expat_ctx_t *)ud;
    if (ctx->aborted || len <= 0) return;
    ev_reset(ctx);
    ev_put_strn(ctx, s, len);
    bp_expat_yield(ctx, EV_CHARACTER_DATA);
}

static void XMLCALL cb_unparsed_entity_decl(void *ud,
                                            const XML_Char *entityName,
                                            const XML_Char *base,
                                            const XML_Char *systemId,
                                            const XML_Char *publicId,
                                            const XML_Char *notationName) {
    bp_expat_ctx_t *ctx = (bp_expat_ctx_t *)ud;
    if (ctx->aborted) return;
    ev_reset(ctx);
    ev_put_cstr(ctx, entityName);
    ev_put_cstr(ctx, base);
    ev_put_cstr(ctx, systemId);
    ev_put_cstr(ctx, publicId);
    ev_put_cstr(ctx, notationName);
    bp_expat_yield(ctx, EV_UNPARSED_ENTITY_DECL);
}

static void XMLCALL cb_notation_decl(void *ud, const XML_Char *notationName,
                                     const XML_Char *base,
                                     const XML_Char *systemId,
                                     const XML_Char *publicId) {
    bp_expat_ctx_t *ctx = (bp_expat_ctx_t *)ud;
    if (ctx->aborted) return;
    ev_reset(ctx);
    ev_put_cstr(ctx, notationName);
    ev_put_cstr(ctx, base);
    ev_put_cstr(ctx, systemId);
    ev_put_cstr(ctx, publicId);
    bp_expat_yield(ctx, EV_NOTATION_DECL);
}

static void XMLCALL cb_start_ns(void *ud, const XML_Char *prefix,
                                const XML_Char *uri) {
    bp_expat_ctx_t *ctx = (bp_expat_ctx_t *)ud;
    if (ctx->aborted) return;
    ev_reset(ctx);
    ev_put_cstr(ctx, prefix);
    ev_put_cstr(ctx, uri);
    bp_expat_yield(ctx, EV_START_NAMESPACE_DECL);
}

static void XMLCALL cb_end_ns(void *ud, const XML_Char *prefix) {
    bp_expat_ctx_t *ctx = (bp_expat_ctx_t *)ud;
    if (ctx->aborted) return;
    ev_reset(ctx);
    ev_put_cstr(ctx, prefix);
    bp_expat_yield(ctx, EV_END_NAMESPACE_DECL);
}

static void XMLCALL cb_comment(void *ud, const XML_Char *data) {
    bp_expat_ctx_t *ctx = (bp_expat_ctx_t *)ud;
    if (ctx->aborted) return;
    ev_reset(ctx);
    ev_put_cstr(ctx, data);
    bp_expat_yield(ctx, EV_COMMENT);
}

static void XMLCALL cb_start_cdata(void *ud) {
    bp_expat_ctx_t *ctx = (bp_expat_ctx_t *)ud;
    if (ctx->aborted) return;
    ev_reset(ctx);
    bp_expat_yield(ctx, EV_START_CDATA);
}

static void XMLCALL cb_end_cdata(void *ud) {
    bp_expat_ctx_t *ctx = (bp_expat_ctx_t *)ud;
    if (ctx->aborted) return;
    ev_reset(ctx);
    bp_expat_yield(ctx, EV_END_CDATA);
}

static void XMLCALL cb_default(void *ud, const XML_Char *s, int len) {
    bp_expat_ctx_t *ctx = (bp_expat_ctx_t *)ud;
    if (ctx->aborted) return;
    ev_reset(ctx);
    ev_put_strn(ctx, s, len);
    bp_expat_yield(ctx, EV_DEFAULT);
}

static void XMLCALL cb_default_expand(void *ud, const XML_Char *s, int len) {
    bp_expat_ctx_t *ctx = (bp_expat_ctx_t *)ud;
    if (ctx->aborted) return;
    ev_reset(ctx);
    ev_put_strn(ctx, s, len);
    bp_expat_yield(ctx, EV_DEFAULT_EXPAND);
}

static int XMLCALL cb_not_standalone(void *ud) {
    bp_expat_ctx_t *ctx = (bp_expat_ctx_t *)ud;
    if (ctx->aborted) return XML_STATUS_ERROR;
    ev_reset(ctx);
    int32_t r = bp_expat_yield(ctx, EV_NOT_STANDALONE);
    if (ctx->aborted) return XML_STATUS_ERROR;
    return r ? XML_STATUS_OK : XML_STATUS_ERROR;
}

static int XMLCALL cb_external_entity_ref(XML_Parser p,
                                         const XML_Char *context,
                                         const XML_Char *base,
                                         const XML_Char *systemId,
                                         const XML_Char *publicId) {
    bp_expat_ctx_t *ctx = (bp_expat_ctx_t *)XML_GetUserData(p);
    if (ctx->aborted) return XML_STATUS_ERROR;
    ev_reset(ctx);
    ev_put_cstr(ctx, context);
    ev_put_cstr(ctx, base);
    ev_put_cstr(ctx, systemId);
    ev_put_cstr(ctx, publicId);
    int32_t r = bp_expat_yield(ctx, EV_EXTERNAL_ENTITY_REF);
    if (ctx->aborted) return XML_STATUS_ERROR;
    return r ? XML_STATUS_OK : XML_STATUS_ERROR;
}

static void XMLCALL cb_start_doctype(void *ud, const XML_Char *doctypeName,
                                     const XML_Char *sysid,
                                     const XML_Char *pubid,
                                     int has_internal_subset) {
    bp_expat_ctx_t *ctx = (bp_expat_ctx_t *)ud;
    if (ctx->aborted) return;
    ev_reset(ctx);
    ev_put_cstr(ctx, doctypeName);
    ev_put_cstr(ctx, sysid);
    ev_put_cstr(ctx, pubid);
    ev_put_i32(ctx, has_internal_subset ? 1 : 0);
    bp_expat_yield(ctx, EV_START_DOCTYPE_DECL);
}

static void XMLCALL cb_end_doctype(void *ud) {
    bp_expat_ctx_t *ctx = (bp_expat_ctx_t *)ud;
    if (ctx->aborted) return;
    ev_reset(ctx);
    bp_expat_yield(ctx, EV_END_DOCTYPE_DECL);
}

static void XMLCALL cb_entity_decl(void *ud, const XML_Char *entityName,
                                   int is_parameter_entity,
                                   const XML_Char *value, int value_length,
                                   const XML_Char *base,
                                   const XML_Char *systemId,
                                   const XML_Char *publicId,
                                   const XML_Char *notationName) {
    bp_expat_ctx_t *ctx = (bp_expat_ctx_t *)ud;
    if (ctx->aborted) return;
    ev_reset(ctx);
    ev_put_cstr(ctx, entityName);
    ev_put_i32(ctx, is_parameter_entity ? 1 : 0);
    ev_put_strn(ctx, value, value_length);
    ev_put_cstr(ctx, base);
    ev_put_cstr(ctx, systemId);
    ev_put_cstr(ctx, publicId);
    ev_put_cstr(ctx, notationName);
    bp_expat_yield(ctx, EV_ENTITY_DECL);
}

static void XMLCALL cb_xml_decl(void *ud, const XML_Char *version,
                                const XML_Char *encoding, int standalone) {
    bp_expat_ctx_t *ctx = (bp_expat_ctx_t *)ud;
    if (ctx->aborted) return;
    ev_reset(ctx);
    ev_put_cstr(ctx, version);
    ev_put_cstr(ctx, encoding);
    ev_put_i32(ctx, (int32_t)standalone);
    bp_expat_yield(ctx, EV_XML_DECL);
}

static void XMLCALL cb_element_decl(void *ud, const XML_Char *name,
                                    XML_Content *model) {
    bp_expat_ctx_t *ctx = (bp_expat_ctx_t *)ud;
    if (ctx->aborted) {
        XML_FreeContentModel(ctx->parser, model);
        return;
    }
    ev_reset(ctx);
    ev_put_cstr(ctx, name);
    ev_put_model(ctx, model);
    XML_FreeContentModel(ctx->parser, model);
    bp_expat_yield(ctx, EV_ELEMENT_DECL);
}

static void XMLCALL cb_attlist_decl(void *ud, const XML_Char *elname,
                                    const XML_Char *attname,
                                    const XML_Char *att_type,
                                    const XML_Char *dflt, int isrequired) {
    bp_expat_ctx_t *ctx = (bp_expat_ctx_t *)ud;
    if (ctx->aborted) return;
    ev_reset(ctx);
    ev_put_cstr(ctx, elname);
    ev_put_cstr(ctx, attname);
    ev_put_cstr(ctx, att_type);
    ev_put_cstr(ctx, dflt);
    ev_put_i32(ctx, isrequired ? 1 : 0);
    bp_expat_yield(ctx, EV_ATTLIST_DECL);
}

static void XMLCALL cb_skipped_entity(void *ud, const XML_Char *entityName,
                                      int is_parameter_entity) {
    bp_expat_ctx_t *ctx = (bp_expat_ctx_t *)ud;
    if (ctx->aborted) return;
    ev_reset(ctx);
    ev_put_cstr(ctx, entityName);
    ev_put_i32(ctx, is_parameter_entity ? 1 : 0);
    bp_expat_yield(ctx, EV_SKIPPED_ENTITY);
}

static int XMLCALL cb_unknown_encoding(void *ud, const XML_Char *name,
                                       XML_Encoding *info) {
    bp_expat_ctx_t *ctx = (bp_expat_ctx_t *)ud;
    if (ctx->aborted) return XML_STATUS_ERROR;
    ev_reset(ctx);
    ev_put_cstr(ctx, name);
    int32_t ok = bp_expat_yield(ctx, EV_UNKNOWN_ENCODING);
    if (ctx->aborted || !ok) return XML_STATUS_ERROR;
    for (int i = 0; i < 256; i++) {
        info->map[i] = ctx->enc_map[i];
    }
    info->data = NULL;
    info->convert = NULL;
    info->release = NULL;
    return XML_STATUS_OK;
}

static void bp_expat_sync_handlers(bp_expat_ctx_t *ctx, uint32_t m) {
    XML_Parser p = ctx->parser;
    XML_SetElementHandler(p,
        (m & HBIT(EV_START_ELEMENT)) ? cb_start_element : NULL,
        (m & HBIT(EV_END_ELEMENT)) ? cb_end_element : NULL);
    XML_SetProcessingInstructionHandler(p,
        (m & HBIT(EV_PROCESSING_INSTRUCTION)) ? cb_pi : NULL);
    XML_SetCharacterDataHandler(p,
        (m & HBIT(EV_CHARACTER_DATA)) ? cb_char_data : NULL);
    XML_SetUnparsedEntityDeclHandler(p,
        (m & HBIT(EV_UNPARSED_ENTITY_DECL)) ? cb_unparsed_entity_decl : NULL);
    XML_SetNotationDeclHandler(p,
        (m & HBIT(EV_NOTATION_DECL)) ? cb_notation_decl : NULL);
    XML_SetNamespaceDeclHandler(p,
        (m & HBIT(EV_START_NAMESPACE_DECL)) ? cb_start_ns : NULL,
        (m & HBIT(EV_END_NAMESPACE_DECL)) ? cb_end_ns : NULL);
    XML_SetCommentHandler(p,
        (m & HBIT(EV_COMMENT)) ? cb_comment : NULL);
    XML_SetCdataSectionHandler(p,
        (m & HBIT(EV_START_CDATA)) ? cb_start_cdata : NULL,
        (m & HBIT(EV_END_CDATA)) ? cb_end_cdata : NULL);
    int has_exp = (m & HBIT(EV_DEFAULT_EXPAND)) != 0;
    int has_def = (m & HBIT(EV_DEFAULT)) != 0;
    int prefer_exp = (m & HBIT_DEFAULT_PREFER_EXPAND) != 0;
    if (has_exp && (!has_def || prefer_exp)) {
        XML_SetDefaultHandlerExpand(p, cb_default_expand);
    } else if (has_def) {
        XML_SetDefaultHandler(p, cb_default);
    } else {
        XML_SetDefaultHandlerExpand(p, NULL);
    }
    XML_SetNotStandaloneHandler(p,
        (m & HBIT(EV_NOT_STANDALONE)) ? cb_not_standalone : NULL);
    XML_SetExternalEntityRefHandler(p,
        (m & HBIT(EV_EXTERNAL_ENTITY_REF)) ? cb_external_entity_ref : NULL);
    XML_SetDoctypeDeclHandler(p,
        (m & HBIT(EV_START_DOCTYPE_DECL)) ? cb_start_doctype : NULL,
        (m & HBIT(EV_END_DOCTYPE_DECL)) ? cb_end_doctype : NULL);
    XML_SetEntityDeclHandler(p,
        (m & HBIT(EV_ENTITY_DECL)) ? cb_entity_decl : NULL);
    XML_SetXmlDeclHandler(p,
        (m & HBIT(EV_XML_DECL)) ? cb_xml_decl : NULL);
    XML_SetElementDeclHandler(p,
        (m & HBIT(EV_ELEMENT_DECL)) ? cb_element_decl : NULL);
    XML_SetAttlistDeclHandler(p,
        (m & HBIT(EV_ATTLIST_DECL)) ? cb_attlist_decl : NULL);
    XML_SetSkippedEntityHandler(p,
        (m & HBIT(EV_SKIPPED_ENTITY)) ? cb_skipped_entity : NULL);
    XML_SetUnknownEncodingHandler(p, cb_unknown_encoding, ctx);
    ctx->applied_mask = m;
}

static void *bp_expat_worker(void *arg) {
    bp_expat_ctx_t *ctx = (bp_expat_ctx_t *)arg;
    bp_expat_sync_handlers(ctx, ctx->handler_mask);

    enum XML_Status st = XML_STATUS_OK;
    if (ctx->feed_len == 0) {
        st = XML_Parse(ctx->parser, "", 0, ctx->feed_final);
    } else {
        size_t pos = 0;
        while (pos < ctx->feed_len) {
            size_t rem = ctx->feed_len - pos;
            int chunk = (rem > (size_t)INT_MAX) ? INT_MAX : (int)rem;
            int is_last = (pos + (size_t)chunk == ctx->feed_len);
            st = XML_Parse(ctx->parser,
                (const char *)(ctx->feed_buf + pos), chunk,
                is_last ? ctx->feed_final : 0);
            if (st != XML_STATUS_OK) break;
            pos += (size_t)chunk;
        }
    }

    pthread_mutex_lock(&ctx->mu);
    if (ctx->ev_oom) {
        ctx->parse_status = -2;
    } else {
        ctx->parse_status = (st == XML_STATUS_OK) ? 1 : 0;
    }
    ctx->ev_kind = EV_DONE;
    ctx->state = 4; /* done */
    pthread_cond_signal(&ctx->cv_to_blood);
    pthread_mutex_unlock(&ctx->mu);
    return NULL;
}

/* ---- Module info FFI functions ----------------------------------------- */

int32_t bp_expat_version(uint8_t *buf, size_t cap) {
    const char *v = XML_ExpatVersion();
    if (!v) return 0;
    size_t n = strlen(v);
    if (n > cap) n = cap;
    if (n > 0 && buf) memcpy(buf, v, n);
    return (int32_t)n;
}

void bp_expat_version_info(int32_t *out3, size_t out3_n) {
    if (!out3 || out3_n < 3) return;
    XML_Expat_Version vi = XML_ExpatVersionInfo();
    out3[0] = (int32_t)vi.major;
    out3[1] = (int32_t)vi.minor;
    out3[2] = (int32_t)vi.micro;
}

int32_t bp_expat_error_string(int32_t code, uint8_t *buf, size_t cap) {
    if (code <= 0) return -1;
    const XML_LChar *s = XML_ErrorString((enum XML_Error)code);
    if (!s) return -1;
    size_t n = strlen(s);
    if (n > cap) n = cap;
    if (n > 0 && buf) memcpy(buf, s, n);
    return (int32_t)n;
}

int32_t bp_expat_feature_count(void) {
    const XML_Feature *f = XML_GetFeatureList();
    int32_t n = 0;
    if (!f) return 0;
    while (f[n].feature != XML_FEATURE_END) n++;
    return n;
}

int32_t bp_expat_feature_at(int32_t idx, uint8_t *nbuf, size_t ncap,
                            int64_t *vout, size_t vout_n) {
    const XML_Feature *f = XML_GetFeatureList();
    if (!f || idx < 0) return -1;
    int32_t i = 0;
    while (f[i].feature != XML_FEATURE_END) {
        if (i == idx) {
            if (vout && vout_n >= 1) vout[0] = (int64_t)f[i].value;
            const char *nm = f[i].name ? f[i].name : "";
            size_t n = strlen(nm);
            if (n > ncap) n = ncap;
            if (n > 0 && nbuf) memcpy(nbuf, nm, n);
            return (int32_t)n;
        }
        i++;
    }
    return -1;
}

/* ---- Parser lifecycle & control FFI functions -------------------------- */

static bp_expat_ctx_t *bp_expat_wrap(XML_Parser p) {
    if (!p) return NULL;
    bp_expat_ctx_t *ctx = (bp_expat_ctx_t *)calloc(1, sizeof(bp_expat_ctx_t));
    if (!ctx) {
        XML_ParserFree(p);
        return NULL;
    }
    ctx->parser = p;
#if XML_MAJOR_VERSION > 2 || (XML_MAJOR_VERSION == 2 && XML_MINOR_VERSION >= 6)
    ctx->reparse_deferral = 1;
#else
    ctx->reparse_deferral = 0;
#endif
    pthread_mutex_init(&ctx->mu, NULL);
    pthread_cond_init(&ctx->cv_to_blood, NULL);
    pthread_cond_init(&ctx->cv_to_c, NULL);
    XML_SetUserData(p, ctx);
    XML_SetUnknownEncodingHandler(p, cb_unknown_encoding, ctx);
    return ctx;
}

uint64_t bp_expat_new(int32_t has_enc, const uint8_t *enc, size_t enc_len,
                      int32_t has_sep, uint8_t sep) {
    char *enc_s = NULL;
    if (has_enc) {
        enc_s = (char *)malloc(enc_len + 1);
        if (!enc_s) return 0;
        if (enc_len > 0 && enc) memcpy(enc_s, enc, enc_len);
        enc_s[enc_len] = '\0';
    }
    XML_Parser p = has_sep
        ? XML_ParserCreateNS(enc_s, (XML_Char)sep)
        : XML_ParserCreate(enc_s);
    free(enc_s);
    bp_expat_ctx_t *ctx = bp_expat_wrap(p);
    return (uint64_t)(uintptr_t)ctx;
}

uint64_t bp_expat_new_external(uint64_t parent_h,
                               int32_t has_ctx, const uint8_t *c_s, size_t c_len,
                               int32_t has_enc, const uint8_t *e_s, size_t e_len) {
    if (!parent_h) return 0;
    bp_expat_ctx_t *pctx = (bp_expat_ctx_t *)(uintptr_t)parent_h;
    char *ctx_z = NULL;
    char *enc_z = NULL;
    if (has_ctx) {
        ctx_z = (char *)malloc(c_len + 1);
        if (!ctx_z) return 0;
        if (c_len > 0 && c_s) memcpy(ctx_z, c_s, c_len);
        ctx_z[c_len] = '\0';
    }
    if (has_enc) {
        enc_z = (char *)malloc(e_len + 1);
        if (!enc_z) { free(ctx_z); return 0; }
        if (e_len > 0 && e_s) memcpy(enc_z, e_s, e_len);
        enc_z[e_len] = '\0';
    }
    XML_Parser child = XML_ExternalEntityParserCreate(pctx->parser, ctx_z, enc_z);
    free(ctx_z);
    free(enc_z);
    bp_expat_ctx_t *cctx = bp_expat_wrap(child);
    return (uint64_t)(uintptr_t)cctx;
}

void bp_expat_free(uint64_t handle) {
    if (!handle) return;
    bp_expat_ctx_t *ctx = (bp_expat_ctx_t *)(uintptr_t)handle;
    if (ctx->worker_active) {
        pthread_mutex_lock(&ctx->mu);
        ctx->reply_abort = 1;
        ctx->state = 3;
        pthread_cond_signal(&ctx->cv_to_c);
        pthread_mutex_unlock(&ctx->mu);
        pthread_join(ctx->worker, NULL);
        ctx->worker_active = 0;
    }
    if (ctx->parser) {
        XML_ParserFree(ctx->parser);
        ctx->parser = NULL;
    }
    pthread_cond_destroy(&ctx->cv_to_c);
    pthread_cond_destroy(&ctx->cv_to_blood);
    pthread_mutex_destroy(&ctx->mu);
    free(ctx->feed_buf);
    free(ctx->ev_buf);
    free(ctx);
}

int32_t bp_expat_set_base(uint64_t handle, const uint8_t *base, size_t len) {
    if (!handle) return 0;
    bp_expat_ctx_t *ctx = (bp_expat_ctx_t *)(uintptr_t)handle;
    char *z = (char *)malloc(len + 1);
    if (!z) return 0;
    if (len > 0 && base) memcpy(z, base, len);
    z[len] = '\0';
    enum XML_Status st = XML_SetBase(ctx->parser, z);
    free(z);
    return (st == XML_STATUS_OK) ? 1 : 0;
}

int32_t bp_expat_get_base(uint64_t handle, uint8_t *buf, size_t cap) {
    if (!handle) return -1;
    bp_expat_ctx_t *ctx = (bp_expat_ctx_t *)(uintptr_t)handle;
    const XML_Char *b = XML_GetBase(ctx->parser);
    if (!b) return -1;
    size_t n = strlen(b);
    if (n > (size_t)INT32_MAX) n = (size_t)INT32_MAX;
    size_t cpy = (n < cap) ? n : cap;
    if (cpy > 0 && buf) memcpy(buf, b, cpy);
    return (int32_t)n;
}

#define BP_EXPAT_VERSION \
    (XML_MAJOR_VERSION * 10000 + XML_MINOR_VERSION * 100 + XML_MICRO_VERSION)

int32_t bp_expat_set_threshold(uint64_t handle, int32_t alloc, uint64_t n) {
    bp_expat_ctx_t *ctx = (bp_expat_ctx_t *)(uintptr_t)handle;
    if (!ctx) return 0;
#if BP_EXPAT_VERSION >= 20702
    if (alloc) return XML_SetAllocTrackerActivationThreshold(ctx->parser, n);
#endif
#if BP_EXPAT_VERSION >= 20400
    if (!alloc)
        return XML_SetBillionLaughsAttackProtectionActivationThreshold(
            ctx->parser, n);
#endif
    return 0;
}

int32_t bp_expat_set_factor(uint64_t handle, int32_t alloc, double value) {
    bp_expat_ctx_t *ctx = (bp_expat_ctx_t *)(uintptr_t)handle;
    float factor = (float)value;
    if (isnan(factor) || factor < 1.0f) return -1;
    if (!ctx) return 0;
#if BP_EXPAT_VERSION >= 20702
    if (alloc)
        return XML_SetAllocTrackerMaximumAmplification(ctx->parser, factor);
#endif
#if BP_EXPAT_VERSION >= 20400
    if (!alloc)
        return XML_SetBillionLaughsAttackProtectionMaximumAmplification(
            ctx->parser, factor);
#endif
    return 0;
}

int32_t bp_expat_set_param_entity(uint64_t handle, int32_t flag) {
    if (!handle) return 0;
    bp_expat_ctx_t *ctx = (bp_expat_ctx_t *)(uintptr_t)handle;
    return XML_SetParamEntityParsing(ctx->parser,
        (enum XML_ParamEntityParsing)flag);
}

int32_t bp_expat_use_foreign_dtd(uint64_t handle, int32_t flag) {
    if (!handle) return 0;
    bp_expat_ctx_t *ctx = (bp_expat_ctx_t *)(uintptr_t)handle;
    return (int32_t)XML_UseForeignDTD(ctx->parser, flag ? XML_TRUE : XML_FALSE);
}

void bp_expat_set_return_ns_triplet(uint64_t handle, int32_t flag) {
    if (!handle) return;
    bp_expat_ctx_t *ctx = (bp_expat_ctx_t *)(uintptr_t)handle;
    XML_SetReturnNSTriplet(ctx->parser, flag ? 1 : 0);
}

int32_t bp_expat_set_reparse_deferral(uint64_t handle, int32_t flag) {
    if (!handle) return 0;
    bp_expat_ctx_t *ctx = (bp_expat_ctx_t *)(uintptr_t)handle;
#if XML_MAJOR_VERSION > 2 || (XML_MAJOR_VERSION == 2 && XML_MINOR_VERSION >= 6)
    XML_Bool ok = XML_SetReparseDeferralEnabled(ctx->parser,
        flag ? XML_TRUE : XML_FALSE);
    if (ok) {
        ctx->reparse_deferral = flag ? 1 : 0;
    }
    return ok ? 1 : 0;
#else
    (void)ctx; (void)flag;
    return 0;
#endif
}

int32_t bp_expat_get_reparse_deferral(uint64_t handle) {
    if (!handle) return 0;
    bp_expat_ctx_t *ctx = (bp_expat_ctx_t *)(uintptr_t)handle;
    return ctx->reparse_deferral ? 1 : 0;
}

int32_t bp_expat_get_input_context(uint64_t handle, uint8_t *buf, size_t cap) {
    if (!handle) return -1;
    bp_expat_ctx_t *ctx = (bp_expat_ctx_t *)(uintptr_t)handle;
    int offset = 0, size = 0;
    const char *p = XML_GetInputContext(ctx->parser, &offset, &size);
    if (!p || offset < 0 || size < offset) return -1;
    size_t n = (size_t)(size - offset);
    if (n > (size_t)INT32_MAX) n = (size_t)INT32_MAX;
    size_t cpy = (n < cap) ? n : cap;
    if (cpy > 0 && buf) memcpy(buf, p + offset, cpy);
    return (int32_t)n;
}

void bp_expat_get_positions(uint64_t handle, int64_t *out7, size_t out7_n) {
    if (!out7 || out7_n < 7) return;
    memset(out7, 0, 7 * sizeof(int64_t));
    if (!handle) return;
    bp_expat_ctx_t *ctx = (bp_expat_ctx_t *)(uintptr_t)handle;
    out7[0] = (int64_t)XML_GetErrorCode(ctx->parser);
    out7[1] = (int64_t)XML_GetErrorLineNumber(ctx->parser);
    out7[2] = (int64_t)XML_GetErrorColumnNumber(ctx->parser);
    out7[3] = (int64_t)XML_GetErrorByteIndex(ctx->parser);
    out7[4] = (int64_t)XML_GetCurrentLineNumber(ctx->parser);
    out7[5] = (int64_t)XML_GetCurrentColumnNumber(ctx->parser);
    out7[6] = (int64_t)XML_GetCurrentByteIndex(ctx->parser);
}

/* ---- Parse coroutine start / continue ---------------------------------- */

static int32_t bp_expat_wait_event(bp_expat_ctx_t *ctx) {
    pthread_mutex_lock(&ctx->mu);
    while (ctx->state != 2 && ctx->state != 4) {
        pthread_cond_wait(&ctx->cv_to_blood, &ctx->mu);
    }
    int32_t ev = ctx->ev_kind;
    int done = (ctx->state == 4);
    pthread_mutex_unlock(&ctx->mu);

    if (done && ctx->worker_active) {
        pthread_join(ctx->worker, NULL);
        ctx->worker_active = 0;
        free(ctx->feed_buf);
        ctx->feed_buf = NULL;
        ctx->feed_len = 0;
        ctx->state = 0;
    }
    return ev;
}

int32_t bp_expat_parse_start(uint64_t handle, const uint8_t *data,
                             size_t data_len, int32_t isfinal,
                             uint32_t handler_mask) {
    if (!handle) return EV_DONE;
    bp_expat_ctx_t *ctx = (bp_expat_ctx_t *)(uintptr_t)handle;
    if (ctx->worker_active) {
        ctx->parse_status = -3;
        return EV_DONE;
    }
    free(ctx->feed_buf);
    ctx->feed_buf = NULL;
    ctx->feed_len = data_len;
    if (data_len > 0) {
        ctx->feed_buf = (uint8_t *)malloc(data_len);
        if (!ctx->feed_buf) {
            ctx->parse_status = -2;
            return EV_DONE;
        }
        memcpy(ctx->feed_buf, data, data_len);
    }
    ctx->feed_final = isfinal ? 1 : 0;
    ctx->handler_mask = handler_mask;
    ctx->aborted = 0;
    ctx->ev_oom = 0;
    ctx->reply_int = 0;
    ctx->reply_abort = 0;
    ctx->parse_status = 1;
    ctx->state = 1;

    pthread_attr_t attr;
    pthread_attr_init(&attr);
    pthread_attr_setstacksize(&attr, 2 * 1024 * 1024);
    int r = pthread_create(&ctx->worker, &attr, bp_expat_worker, ctx);
    pthread_attr_destroy(&attr);
    if (r != 0) {
        free(ctx->feed_buf);
        ctx->feed_buf = NULL;
        ctx->parse_status = -3;
        ctx->state = 0;
        return EV_DONE;
    }
    ctx->worker_active = 1;
    return bp_expat_wait_event(ctx);
}

int32_t bp_expat_parse_continue(uint64_t handle, int32_t reply_int,
                                int32_t abort, uint32_t handler_mask) {
    if (!handle) return EV_DONE;
    bp_expat_ctx_t *ctx = (bp_expat_ctx_t *)(uintptr_t)handle;
    if (!ctx->worker_active) return EV_DONE;
    pthread_mutex_lock(&ctx->mu);
    ctx->reply_int = reply_int;
    ctx->reply_abort = abort ? 1 : 0;
    ctx->handler_mask = handler_mask;
    ctx->state = 3; /* reply_ready */
    pthread_cond_signal(&ctx->cv_to_c);
    pthread_mutex_unlock(&ctx->mu);
    return bp_expat_wait_event(ctx);
}

int32_t bp_expat_parse_status(uint64_t handle) {
    if (!handle) return 0;
    bp_expat_ctx_t *ctx = (bp_expat_ctx_t *)(uintptr_t)handle;
    return ctx->parse_status;
}

void bp_expat_set_utf8(uint64_t handle) {
    if (!handle) return;
    bp_expat_ctx_t *ctx = (bp_expat_ctx_t *)(uintptr_t)handle;
    if (ctx->parser) {
        XML_SetEncoding(ctx->parser, "utf-8");
    }
}

uint64_t bp_expat_ev_len(uint64_t handle) {
    if (!handle) return 0;
    bp_expat_ctx_t *ctx = (bp_expat_ctx_t *)(uintptr_t)handle;
    return (uint64_t)ctx->ev_len;
}

void bp_expat_copy_ev(uint64_t handle, uint8_t *dst, size_t len) {
    if (!handle || !dst || len == 0) return;
    bp_expat_ctx_t *ctx = (bp_expat_ctx_t *)(uintptr_t)handle;
    size_t n = (len < ctx->ev_len) ? len : ctx->ev_len;
    if (n > 0 && ctx->ev_buf) memcpy(dst, ctx->ev_buf, n);
}

void bp_expat_set_enc_map(uint64_t handle, const int32_t *map256,
                          size_t map_len) {
    if (!handle || !map256) return;
    bp_expat_ctx_t *ctx = (bp_expat_ctx_t *)(uintptr_t)handle;
    size_t n = (map_len < 256) ? map_len : 256;
    for (size_t i = 0; i < n; i++) {
        ctx->enc_map[i] = map256[i];
    }
}
