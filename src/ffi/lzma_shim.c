#include <lzma.h>
#include <limits.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#define BP_LZMA_OK          0
#define BP_LZMA_ERR_FLUSHED 100
#define BP_LZMA_ERR_EOF     101
#define BP_LZMA_ERR_NOT_INIT 102

#define BP_FMT_AUTO  0
#define BP_FMT_XZ    1
#define BP_FMT_ALONE 2
#define BP_FMT_RAW   3

#define BP_CHECK_UNKNOWN 16

#define BP_FILTER_STRIDE 12

/* Filter field bitmask in w[1] */
#define BPF_PRESET       (1ULL << 0)
#define BPF_DICT_SIZE    (1ULL << 1)
#define BPF_LC           (1ULL << 2)
#define BPF_LP           (1ULL << 3)
#define BPF_PB           (1ULL << 4)
#define BPF_MODE         (1ULL << 5)
#define BPF_NICE_LEN     (1ULL << 6)
#define BPF_MF           (1ULL << 7)
#define BPF_DEPTH        (1ULL << 8)
#define BPF_DIST         (1ULL << 9)
#define BPF_START_OFFSET (1ULL << 10)

typedef struct {
    lzma_stream strm;
    int is_comp;
    int active;
    int flushed;
    int eof;
    int needs_input;
    int check;

    uint8_t *in_buf;
    size_t in_cap;
    size_t in_off;
    size_t in_len;

    uint8_t *out_buf;
    size_t out_cap;
    size_t out_len;
} bp_lzma_ctx_t;

typedef union {
    lzma_options_lzma lzma;
    lzma_options_delta delta;
    lzma_options_bcj bcj;
} bp_lzma_opt_u;

static int bp_lzma_fill_filter(const uint64_t *w, lzma_filter *flt,
                               bp_lzma_opt_u *opt) {
    uint64_t id = w[0];
    uint64_t mask = w[1];
    flt->id = (lzma_vli)id;
    flt->options = NULL;

    if (id == LZMA_FILTER_LZMA1 || id == LZMA_FILTER_LZMA2) {
        uint32_t preset = (mask & BPF_PRESET) ? (uint32_t)w[2] : LZMA_PRESET_DEFAULT;
        if (lzma_lzma_preset(&opt->lzma, preset)) {
            return (int)LZMA_OPTIONS_ERROR;
        }
        if (mask & BPF_DICT_SIZE) opt->lzma.dict_size = (uint32_t)w[3];
        if (mask & BPF_LC)        opt->lzma.lc = (uint32_t)w[4];
        if (mask & BPF_LP)        opt->lzma.lp = (uint32_t)w[5];
        if (mask & BPF_PB)        opt->lzma.pb = (uint32_t)w[6];
        if (mask & BPF_MODE)      opt->lzma.mode = (lzma_mode)w[7];
        if (mask & BPF_NICE_LEN)  opt->lzma.nice_len = (uint32_t)w[8];
        if (mask & BPF_MF)        opt->lzma.mf = (lzma_match_finder)w[9];
        if (mask & BPF_DEPTH)     opt->lzma.depth = (uint32_t)w[10];
        flt->options = &opt->lzma;
        return (int)LZMA_OK;
    }
    if (id == LZMA_FILTER_DELTA) {
        memset(&opt->delta, 0, sizeof(opt->delta));
        opt->delta.type = LZMA_DELTA_TYPE_BYTE;
        opt->delta.dist = (mask & BPF_DIST) ? (uint32_t)w[11] : 1U;
        flt->options = &opt->delta;
        return (int)LZMA_OK;
    }
    if (id == LZMA_FILTER_X86 || id == LZMA_FILTER_IA64 ||
        id == LZMA_FILTER_ARM || id == LZMA_FILTER_ARMTHUMB ||
        id == LZMA_FILTER_SPARC || id == LZMA_FILTER_POWERPC) {
        memset(&opt->bcj, 0, sizeof(opt->bcj));
        if (mask & BPF_START_OFFSET) {
            opt->bcj.start_offset = (uint32_t)w[11];
        }
        flt->options = &opt->bcj;
        return (int)LZMA_OK;
    }
    return (int)LZMA_OPTIONS_ERROR;
}

static int bp_lzma_build_chain(const uint64_t *words, size_t nwords,
                               lzma_filter filters[LZMA_FILTERS_MAX + 1],
                               bp_lzma_opt_u opts[LZMA_FILTERS_MAX]) {
    size_t n = nwords / BP_FILTER_STRIDE;
    if (n > LZMA_FILTERS_MAX) {
        return (int)LZMA_OPTIONS_ERROR;
    }
    for (size_t i = 0; i < n; i++) {
        int r = bp_lzma_fill_filter(words + i * BP_FILTER_STRIDE,
                                    &filters[i], &opts[i]);
        if (r != (int)LZMA_OK) {
            return r;
        }
    }
    filters[n].id = LZMA_VLI_UNKNOWN;
    filters[n].options = NULL;
    return (int)LZMA_OK;
}

static int bp_lzma_out_grow(bp_lzma_ctx_t *ctx, size_t need_more) {
    if (need_more > SIZE_MAX - ctx->out_len) {
        return (int)LZMA_MEM_ERROR;
    }
    size_t req = ctx->out_len + need_more;
    if (req <= ctx->out_cap) {
        return (int)LZMA_OK;
    }
    size_t ncap = ctx->out_cap ? ctx->out_cap : 16384;
    while (ncap < req) {
        if (ncap > SIZE_MAX / 2) {
            ncap = req;
            break;
        }
        ncap *= 2;
    }
    uint8_t *p = (uint8_t *)realloc(ctx->out_buf, ncap);
    if (!p) {
        return (int)LZMA_MEM_ERROR;
    }
    ctx->out_buf = p;
    ctx->out_cap = ncap;
    return (int)LZMA_OK;
}

static int bp_lzma_park_set(bp_lzma_ctx_t *ctx, const uint8_t *p1, size_t n1,
                            const uint8_t *p2, size_t n2) {
    if (n1 > SIZE_MAX - n2) {
        return (int)LZMA_MEM_ERROR;
    }
    size_t total = n1 + n2;
    if (total == 0) {
        ctx->in_off = 0;
        ctx->in_len = 0;
        return (int)LZMA_OK;
    }
    if (total > ctx->in_cap) {
        uint8_t *nb = (uint8_t *)malloc(total);
        if (!nb) {
            return (int)LZMA_MEM_ERROR;
        }
        if (n1 > 0) memcpy(nb, p1, n1);
        if (n2 > 0) memcpy(nb + n1, p2, n2);
        free(ctx->in_buf);
        ctx->in_buf = nb;
        ctx->in_cap = total;
        ctx->in_off = 0;
        ctx->in_len = total;
        return (int)LZMA_OK;
    }
    if (n1 > 0 && p1 != ctx->in_buf) {
        memmove(ctx->in_buf, p1, n1);
    }
    if (n2 > 0) {
        memmove(ctx->in_buf + n1, p2, n2);
    }
    ctx->in_off = 0;
    ctx->in_len = total;
    return (int)LZMA_OK;
}

int32_t bp_lzma_is_check_supported(int32_t check_id) {
    if (check_id < 0 || check_id > LZMA_CHECK_ID_MAX) {
        return 0;
    }
    return lzma_check_is_supported((lzma_check)check_id) ? 1 : 0;
}

uint64_t bp_lzma_comp_new(int32_t format, int32_t check, uint32_t preset,
                          int32_t has_filters, const uint64_t *fwords,
                          size_t fnwords, int32_t *out_rc, size_t out_rc_n) {
    (void)out_rc_n;
    bp_lzma_ctx_t *ctx = (bp_lzma_ctx_t *)calloc(1, sizeof(bp_lzma_ctx_t));
    if (!ctx) {
        if (out_rc) *out_rc = (int32_t)LZMA_MEM_ERROR;
        return 0;
    }
    ctx->strm = (lzma_stream)LZMA_STREAM_INIT;
    ctx->is_comp = 1;

    lzma_filter filters[LZMA_FILTERS_MAX + 1];
    bp_lzma_opt_u opts[LZMA_FILTERS_MAX];
    lzma_ret r = LZMA_PROG_ERROR;

    if (has_filters) {
        int br = bp_lzma_build_chain(fwords, fnwords, filters, opts);
        if (br != (int)LZMA_OK) {
            if (out_rc) *out_rc = (int32_t)br;
            free(ctx);
            return 0;
        }
    }

    if (format == BP_FMT_XZ) {
        if (has_filters) {
            r = lzma_stream_encoder(&ctx->strm, filters, (lzma_check)check);
        } else {
            r = lzma_easy_encoder(&ctx->strm, preset, (lzma_check)check);
        }
    } else if (format == BP_FMT_ALONE) {
        if (has_filters) {
            r = lzma_alone_encoder(&ctx->strm, filters[0].options);
        } else {
            lzma_options_lzma opt;
            if (lzma_lzma_preset(&opt, preset)) {
                r = LZMA_OPTIONS_ERROR;
            } else {
                r = lzma_alone_encoder(&ctx->strm, &opt);
            }
        }
    } else if (format == BP_FMT_RAW) {
        if (!has_filters) {
            r = LZMA_OPTIONS_ERROR;
        } else {
            r = lzma_raw_encoder(&ctx->strm, filters);
        }
    }

    if (r != LZMA_OK) {
        if (out_rc) *out_rc = (int32_t)r;
        free(ctx);
        return 0;
    }
    ctx->active = 1;
    if (out_rc) *out_rc = (int32_t)LZMA_OK;
    return (uint64_t)(uintptr_t)ctx;
}

uint64_t bp_lzma_decomp_new(int32_t format, uint64_t memlimit,
                            int32_t has_filters, const uint64_t *fwords,
                            size_t fnwords, int32_t *out_rc, size_t out_rc_n) {
    (void)has_filters;
    (void)out_rc_n;
    bp_lzma_ctx_t *ctx = (bp_lzma_ctx_t *)calloc(1, sizeof(bp_lzma_ctx_t));
    if (!ctx) {
        if (out_rc) *out_rc = (int32_t)LZMA_MEM_ERROR;
        return 0;
    }
    ctx->strm = (lzma_stream)LZMA_STREAM_INIT;
    ctx->is_comp = 0;
    ctx->needs_input = 1;
    ctx->check = BP_CHECK_UNKNOWN;

    uint32_t flags = LZMA_TELL_ANY_CHECK | LZMA_TELL_NO_CHECK;
    lzma_ret r = LZMA_PROG_ERROR;

    if (format == BP_FMT_AUTO) {
        r = lzma_auto_decoder(&ctx->strm, memlimit, flags);
    } else if (format == BP_FMT_XZ) {
        r = lzma_stream_decoder(&ctx->strm, memlimit, flags);
    } else if (format == BP_FMT_ALONE) {
        ctx->check = (int)LZMA_CHECK_NONE;
        r = lzma_alone_decoder(&ctx->strm, memlimit);
    } else if (format == BP_FMT_RAW) {
        ctx->check = (int)LZMA_CHECK_NONE;
        lzma_filter filters[LZMA_FILTERS_MAX + 1];
        bp_lzma_opt_u opts[LZMA_FILTERS_MAX];
        int br = bp_lzma_build_chain(fwords, fnwords, filters, opts);
        if (br != (int)LZMA_OK) {
            if (out_rc) *out_rc = (int32_t)br;
            free(ctx);
            return 0;
        }
        r = lzma_raw_decoder(&ctx->strm, filters);
    }

    if (r != LZMA_OK) {
        if (out_rc) *out_rc = (int32_t)r;
        free(ctx);
        return 0;
    }
    ctx->active = 1;
    if (out_rc) *out_rc = (int32_t)LZMA_OK;
    return (uint64_t)(uintptr_t)ctx;
}

void bp_lzma_free(uint64_t handle) {
    if (!handle) return;
    bp_lzma_ctx_t *ctx = (bp_lzma_ctx_t *)(uintptr_t)handle;
    if (ctx->active) {
        lzma_end(&ctx->strm);
        ctx->active = 0;
    }
    free(ctx->in_buf);
    free(ctx->out_buf);
    free(ctx);
}

static int32_t bp_lzma_comp_run(bp_lzma_ctx_t *ctx, const uint8_t *data,
                                size_t len, lzma_action action) {
    ctx->out_len = 0;
    ctx->strm.next_in = data;
    ctx->strm.avail_in = len;
    for (;;) {
        size_t chunk_out = (ctx->out_len == 0) ? 16384 : 65536;
        int gr = bp_lzma_out_grow(ctx, chunk_out);
        if (gr != (int)LZMA_OK) return (int32_t)gr;

        size_t avail_out = ctx->out_cap - ctx->out_len;
        ctx->strm.next_out = ctx->out_buf + ctx->out_len;
        ctx->strm.avail_out = avail_out;

        lzma_ret r = lzma_code(&ctx->strm, action);
        ctx->out_len += avail_out - ctx->strm.avail_out;

        if (action == LZMA_RUN) {
            if (r != LZMA_OK) return (int32_t)r;
            if (ctx->strm.avail_in == 0 && ctx->strm.avail_out > 0) {
                return BP_LZMA_OK;
            }
        } else {
            if (r == LZMA_STREAM_END) return BP_LZMA_OK;
            if (r != LZMA_OK) return (int32_t)r;
        }
    }
}

int32_t bp_lzma_compress(uint64_t handle, const uint8_t *data, size_t len) {
    if (!handle) return BP_LZMA_ERR_NOT_INIT;
    bp_lzma_ctx_t *ctx = (bp_lzma_ctx_t *)(uintptr_t)handle;
    if (ctx->flushed) return BP_LZMA_ERR_FLUSHED;
    ctx->out_len = 0;
    if (len == 0) return BP_LZMA_OK;
    return bp_lzma_comp_run(ctx, data, len, LZMA_RUN);
}

int32_t bp_lzma_flush(uint64_t handle) {
    if (!handle) return BP_LZMA_ERR_NOT_INIT;
    bp_lzma_ctx_t *ctx = (bp_lzma_ctx_t *)(uintptr_t)handle;
    if (ctx->flushed) return BP_LZMA_ERR_FLUSHED;
    ctx->flushed = 1;
    return bp_lzma_comp_run(ctx, NULL, 0, LZMA_FINISH);
}

/* LZMADecompressor.decompress: decompresses parked input and then `data`
 * into the output buffer of the context, up to `max_length` bytes if that is
 * not negative. Input that is left gets parked for the next call. */
int32_t bp_lzma_decompress(uint64_t handle, const uint8_t *data, size_t len,
                           int64_t max_length) {
    if (!handle) return BP_LZMA_ERR_NOT_INIT;
    bp_lzma_ctx_t *ctx = (bp_lzma_ctx_t *)(uintptr_t)handle;
    ctx->out_len = 0;
    if (ctx->eof) return BP_LZMA_ERR_EOF;

    size_t parked_rem = ctx->in_len - ctx->in_off;
    const uint8_t *src = NULL;
    size_t src_len = 0;
    int using_in_buf = 0;

    if (parked_rem > 0) {
        if (len > 0) {
            int pr = bp_lzma_park_set(ctx, ctx->in_buf + ctx->in_off, parked_rem,
                                      data, len);
            if (pr != (int)LZMA_OK) return (int32_t)pr;
        }
        src = ctx->in_buf + ctx->in_off;
        src_len = ctx->in_len - ctx->in_off;
        using_in_buf = 1;
    } else {
        src = data;
        src_len = len;
        using_in_buf = 0;
    }

    /* No output is wanted, so there is nothing to run. */
    if (max_length == 0) {
        if (!using_in_buf && src_len > 0) {
            int pr = bp_lzma_park_set(ctx, src, src_len, NULL, 0);
            if (pr != (int)LZMA_OK) return (int32_t)pr;
        }
        ctx->needs_input = 0;
        return BP_LZMA_OK;
    }

    ctx->strm.next_in = src;
    ctx->strm.avail_in = src_len;

    for (;;) {
        size_t want_out;
        if (max_length > 0) {
            size_t cap = (size_t)max_length;
            if (ctx->out_len >= cap) break;
            want_out = cap - ctx->out_len;
            if (want_out > 65536) want_out = 65536;
        } else {
            want_out = (ctx->out_len == 0) ? 16384 : 65536;
        }
        int gr = bp_lzma_out_grow(ctx, want_out);
        if (gr != (int)LZMA_OK) return (int32_t)gr;

        size_t avail_out = ctx->out_cap - ctx->out_len;
        if (max_length > 0) {
            size_t rem_cap = (size_t)max_length - ctx->out_len;
            if (avail_out > rem_cap) avail_out = rem_cap;
        }
        ctx->strm.next_out = ctx->out_buf + ctx->out_len;
        ctx->strm.avail_out = avail_out;

        lzma_ret r = lzma_code(&ctx->strm, LZMA_RUN);
        ctx->out_len += avail_out - ctx->strm.avail_out;

        /* These only report the kind of integrity check, not an error. */
        if (r == LZMA_GET_CHECK || r == LZMA_NO_CHECK) {
            ctx->check = (int)lzma_get_check(&ctx->strm);
            r = LZMA_OK;
        }

        if (r == LZMA_STREAM_END) {
            ctx->eof = 1;
            ctx->needs_input = 0;
            int pr = bp_lzma_park_set(ctx, ctx->strm.next_in,
                                      ctx->strm.avail_in, NULL, 0);
            if (pr != (int)LZMA_OK) return (int32_t)pr;
            return BP_LZMA_OK;
        }
        if (r == LZMA_BUF_ERROR) {
            /* No progress possible with current input; wait for more input. */
            break;
        }
        if (r != LZMA_OK) {
            ctx->in_off = 0;
            ctx->in_len = 0;
            return (int32_t)r;
        }
        if (max_length > 0 && ctx->out_len >= (size_t)max_length) {
            break;
        }
        if (ctx->strm.avail_in == 0 && ctx->strm.avail_out > 0) {
            break;
        }
    }

    int pr = bp_lzma_park_set(ctx, ctx->strm.next_in, ctx->strm.avail_in,
                              NULL, 0);
    if (pr != (int)LZMA_OK) return (int32_t)pr;

    size_t rem_parked = ctx->in_len - ctx->in_off;
    if (max_length > 0 && ctx->out_len >= (size_t)max_length) {
        ctx->needs_input = 0;
    } else if (rem_parked > 0) {
        ctx->needs_input = 0;
    } else {
        ctx->needs_input = 1;
    }
    return BP_LZMA_OK;
}

uint64_t bp_lzma_out_len(uint64_t handle) {
    if (!handle) return 0;
    bp_lzma_ctx_t *ctx = (bp_lzma_ctx_t *)(uintptr_t)handle;
    return (uint64_t)ctx->out_len;
}

void bp_lzma_copy_out(uint64_t handle, uint8_t *dst, size_t len) {
    if (!handle || !dst || len == 0) return;
    bp_lzma_ctx_t *ctx = (bp_lzma_ctx_t *)(uintptr_t)handle;
    size_t n = (len < ctx->out_len) ? len : ctx->out_len;
    if (n > 0 && ctx->out_buf) memcpy(dst, ctx->out_buf, n);
}

uint64_t bp_lzma_unused_len(uint64_t handle) {
    if (!handle) return 0;
    bp_lzma_ctx_t *ctx = (bp_lzma_ctx_t *)(uintptr_t)handle;
    if (!ctx->eof) return 0;
    return (uint64_t)(ctx->in_len - ctx->in_off);
}

void bp_lzma_copy_unused(uint64_t handle, uint8_t *dst, size_t len) {
    if (!handle || !dst || len == 0) return;
    bp_lzma_ctx_t *ctx = (bp_lzma_ctx_t *)(uintptr_t)handle;
    if (!ctx->eof) return;
    size_t rem = ctx->in_len - ctx->in_off;
    size_t n = (len < rem) ? len : rem;
    if (n > 0 && ctx->in_buf) memcpy(dst, ctx->in_buf + ctx->in_off, n);
}

int32_t bp_lzma_eof(uint64_t handle) {
    if (!handle) return 0;
    bp_lzma_ctx_t *ctx = (bp_lzma_ctx_t *)(uintptr_t)handle;
    return ctx->eof ? 1 : 0;
}

int32_t bp_lzma_needs_input(uint64_t handle) {
    if (!handle) return 1;
    bp_lzma_ctx_t *ctx = (bp_lzma_ctx_t *)(uintptr_t)handle;
    return ctx->needs_input ? 1 : 0;
}

int32_t bp_lzma_check(uint64_t handle) {
    if (!handle) return BP_CHECK_UNKNOWN;
    bp_lzma_ctx_t *ctx = (bp_lzma_ctx_t *)(uintptr_t)handle;
    return (int32_t)ctx->check;
}

int32_t bp_lzma_encode_props(const uint64_t *fwords, size_t fnwords,
                             uint8_t *out_buf, size_t out_cap,
                             uint64_t *out_len, size_t out_len_n) {
    (void)out_len_n;
    if (fnwords < BP_FILTER_STRIDE) return (int32_t)LZMA_OPTIONS_ERROR;
    lzma_filter flt;
    bp_lzma_opt_u opt;
    int br = bp_lzma_fill_filter(fwords, &flt, &opt);
    if (br != (int)LZMA_OK) return (int32_t)br;

    uint32_t sz = 0;
    lzma_ret r = lzma_properties_size(&sz, &flt);
    if (r != LZMA_OK) return (int32_t)r;
    if ((size_t)sz > out_cap) return (int32_t)LZMA_BUF_ERROR;
    r = lzma_properties_encode(&flt, out_buf);
    if (r != LZMA_OK) return (int32_t)r;
    if (out_len) *out_len = (uint64_t)sz;
    return (int32_t)LZMA_OK;
}

int32_t bp_lzma_decode_props(uint64_t filter_id, const uint8_t *props,
                             size_t props_len, uint64_t *out_words,
                             size_t out_nwords) {
    if (out_nwords < BP_FILTER_STRIDE) return (int32_t)LZMA_PROG_ERROR;
    memset(out_words, 0, BP_FILTER_STRIDE * sizeof(uint64_t));
    lzma_filter flt;
    flt.id = (lzma_vli)filter_id;
    flt.options = NULL;

    lzma_ret r = lzma_properties_decode(&flt, NULL, props, props_len);
    if (r != LZMA_OK) return (int32_t)r;

    out_words[0] = filter_id;
    uint64_t mask = 0;
    if (filter_id == LZMA_FILTER_LZMA1) {
        lzma_options_lzma *o = (lzma_options_lzma *)flt.options;
        if (o) {
            mask |= BPF_LC | BPF_LP | BPF_PB | BPF_DICT_SIZE;
            out_words[3] = (uint64_t)o->dict_size;
            out_words[4] = (uint64_t)o->lc;
            out_words[5] = (uint64_t)o->lp;
            out_words[6] = (uint64_t)o->pb;
        }
    } else if (filter_id == LZMA_FILTER_LZMA2) {
        lzma_options_lzma *o = (lzma_options_lzma *)flt.options;
        if (o) {
            mask |= BPF_DICT_SIZE;
            out_words[3] = (uint64_t)o->dict_size;
        }
    } else if (filter_id == LZMA_FILTER_DELTA) {
        lzma_options_delta *o = (lzma_options_delta *)flt.options;
        if (o) {
            mask |= BPF_DIST;
            out_words[11] = (uint64_t)o->dist;
        }
    } else if (filter_id == LZMA_FILTER_X86 ||
               filter_id == LZMA_FILTER_POWERPC ||
               filter_id == LZMA_FILTER_IA64 ||
               filter_id == LZMA_FILTER_ARM ||
               filter_id == LZMA_FILTER_ARMTHUMB ||
               filter_id == LZMA_FILTER_SPARC) {
        lzma_options_bcj *o = (lzma_options_bcj *)flt.options;
        if (o && o->start_offset != 0) {
            mask |= BPF_START_OFFSET;
            out_words[11] = (uint64_t)o->start_offset;
        }
    } else {
        free(flt.options);
        return (int32_t)LZMA_OPTIONS_ERROR;
    }
    out_words[1] = mask;
    free(flt.options);
    return (int32_t)LZMA_OK;
}
