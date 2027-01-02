#include <bzlib.h>
#include <limits.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#define BP_BZ2_OK          0
#define BP_BZ2_ERR_MEM     1
#define BP_BZ2_ERR_DATA    2
#define BP_BZ2_ERR_PARAM   3
#define BP_BZ2_ERR_FLUSHED 4
#define BP_BZ2_ERR_EOF     5
#define BP_BZ2_ERR_OTHER   6
#define BP_BZ2_ERR_FAILED  7

typedef struct {
    bz_stream strm;
    int is_comp;
    int active;
    int flushed;
    int eof;
    int failed;
    int needs_input;

    /* Parked unconsumed input (for capped decompress) or unused_data after EOF */
    uint8_t *in_buf;
    size_t in_cap;
    size_t in_off;
    size_t in_len;

    /* Staging output buffer populated by compress/flush/decompress */
    uint8_t *out_buf;
    size_t out_cap;
    size_t out_len;
} bp_bz2_ctx_t;

static int bp_bz2_map_err(int bzret) {
    switch (bzret) {
        case BZ_OK:
        case BZ_RUN_OK:
        case BZ_FLUSH_OK:
        case BZ_FINISH_OK:
        case BZ_STREAM_END:
            return BP_BZ2_OK;
        case BZ_MEM_ERROR:
            return BP_BZ2_ERR_MEM;
        case BZ_DATA_ERROR:
        case BZ_DATA_ERROR_MAGIC:
            return BP_BZ2_ERR_DATA;
        case BZ_PARAM_ERROR:
            return BP_BZ2_ERR_PARAM;
        default:
            return BP_BZ2_ERR_OTHER;
    }
}

static int bp_bz2_out_grow(bp_bz2_ctx_t *ctx, size_t need_more) {
    if (need_more > SIZE_MAX - ctx->out_len) {
        return BP_BZ2_ERR_MEM;
    }
    size_t req = ctx->out_len + need_more;
    if (req <= ctx->out_cap) {
        return BP_BZ2_OK;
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
        return BP_BZ2_ERR_MEM;
    }
    ctx->out_buf = p;
    ctx->out_cap = ncap;
    return BP_BZ2_OK;
}

static int bp_bz2_park_set(bp_bz2_ctx_t *ctx, const uint8_t *p1, size_t n1,
                           const uint8_t *p2, size_t n2) {
    if (n1 > SIZE_MAX - n2) {
        return BP_BZ2_ERR_MEM;
    }
    size_t total = n1 + n2;
    if (total == 0) {
        ctx->in_off = 0;
        ctx->in_len = 0;
        return BP_BZ2_OK;
    }
    /* Allocate a fresh buffer when p1 aliases ctx->in_buf and we need to grow
     * or shift; otherwise memmove in place. */
    if (total > ctx->in_cap) {
        uint8_t *nb = (uint8_t *)malloc(total);
        if (!nb) {
            return BP_BZ2_ERR_MEM;
        }
        if (n1 > 0) memcpy(nb, p1, n1);
        if (n2 > 0) memcpy(nb + n1, p2, n2);
        free(ctx->in_buf);
        ctx->in_buf = nb;
        ctx->in_cap = total;
        ctx->in_off = 0;
        ctx->in_len = total;
        return BP_BZ2_OK;
    }
    if (n1 > 0 && p1 != ctx->in_buf) {
        memmove(ctx->in_buf, p1, n1);
    }
    if (n2 > 0) {
        memmove(ctx->in_buf + n1, p2, n2);
    }
    ctx->in_off = 0;
    ctx->in_len = total;
    return BP_BZ2_OK;
}

uint64_t bp_bz2_comp_new(int32_t level) {
    if (level < 1 || level > 9) {
        return 0;
    }
    bp_bz2_ctx_t *ctx = (bp_bz2_ctx_t *)calloc(1, sizeof(bp_bz2_ctx_t));
    if (!ctx) {
        return 0;
    }
    ctx->is_comp = 1;
    int r = BZ2_bzCompressInit(&ctx->strm, (int)level, 0, 0);
    if (r != BZ_OK) {
        free(ctx);
        return 0;
    }
    ctx->active = 1;
    return (uint64_t)(uintptr_t)ctx;
}

uint64_t bp_bz2_decomp_new(void) {
    bp_bz2_ctx_t *ctx = (bp_bz2_ctx_t *)calloc(1, sizeof(bp_bz2_ctx_t));
    if (!ctx) {
        return 0;
    }
    ctx->is_comp = 0;
    ctx->needs_input = 1;
    int r = BZ2_bzDecompressInit(&ctx->strm, 0, 0);
    if (r != BZ_OK) {
        free(ctx);
        return 0;
    }
    ctx->active = 1;
    return (uint64_t)(uintptr_t)ctx;
}

void bp_bz2_free(uint64_t handle) {
    if (!handle) {
        return;
    }
    bp_bz2_ctx_t *ctx = (bp_bz2_ctx_t *)(uintptr_t)handle;
    if (ctx->active) {
        if (ctx->is_comp) {
            BZ2_bzCompressEnd(&ctx->strm);
        } else {
            BZ2_bzDecompressEnd(&ctx->strm);
        }
        ctx->active = 0;
    }
    free(ctx->in_buf);
    free(ctx->out_buf);
    free(ctx);
}

static int32_t bp_bz2_comp_run(bp_bz2_ctx_t *ctx, const uint8_t *data,
                               size_t len, int action) {
    ctx->out_len = 0;
    ctx->strm.next_in = NULL;
    ctx->strm.avail_in = 0;
    size_t pos = 0;
    for (;;) {
        size_t chunk_out = (ctx->out_len == 0) ? 16384 : 65536;
        if (bp_bz2_out_grow(ctx, chunk_out) != BP_BZ2_OK) {
            ctx->strm.next_in = NULL;
            ctx->strm.avail_in = 0;
            return BP_BZ2_ERR_MEM;
        }
        size_t avail_out = ctx->out_cap - ctx->out_len;
        if (avail_out > (size_t)UINT_MAX) {
            avail_out = (size_t)UINT_MAX;
        }
        ctx->strm.next_out = (char *)(ctx->out_buf + ctx->out_len);
        ctx->strm.avail_out = (unsigned int)avail_out;

        if (ctx->strm.avail_in == 0 && pos < len) {
            size_t rem = len - pos;
            unsigned int feed = (rem > (size_t)UINT_MAX)
                ? UINT_MAX : (unsigned int)rem;
            ctx->strm.next_in = (char *)(data + pos);
            ctx->strm.avail_in = feed;
            pos += feed;
        }

        unsigned int before_out = ctx->strm.avail_out;
        int ret = BZ2_bzCompress(&ctx->strm, action);
        ctx->out_len += (size_t)(before_out - ctx->strm.avail_out);

        if (action == BZ_RUN) {
            if (ret != BZ_RUN_OK) {
                ctx->strm.next_in = NULL;
                ctx->strm.avail_in = 0;
                return bp_bz2_map_err(ret);
            }
            if (ctx->strm.avail_in == 0 && pos == len) {
                ctx->strm.next_in = NULL;
                return BP_BZ2_OK;
            }
        } else {
            if (ret == BZ_STREAM_END) {
                ctx->strm.next_in = NULL;
                ctx->strm.avail_in = 0;
                return BP_BZ2_OK;
            }
            if (ret != BZ_FINISH_OK) {
                ctx->strm.next_in = NULL;
                ctx->strm.avail_in = 0;
                return bp_bz2_map_err(ret);
            }
        }
    }
}

int32_t bp_bz2_compress(uint64_t handle, const uint8_t *data, size_t len) {
    if (!handle) {
        return BP_BZ2_ERR_PARAM;
    }
    bp_bz2_ctx_t *ctx = (bp_bz2_ctx_t *)(uintptr_t)handle;
    if (ctx->flushed) {
        return BP_BZ2_ERR_FLUSHED;
    }
    ctx->out_len = 0;
    if (len == 0) {
        return BP_BZ2_OK;
    }
    return bp_bz2_comp_run(ctx, data, len, BZ_RUN);
}

int32_t bp_bz2_flush(uint64_t handle) {
    if (!handle) {
        return BP_BZ2_ERR_PARAM;
    }
    bp_bz2_ctx_t *ctx = (bp_bz2_ctx_t *)(uintptr_t)handle;
    if (ctx->flushed) {
        return BP_BZ2_ERR_FLUSHED;
    }
    ctx->flushed = 1;
    ctx->strm.next_in = NULL;
    ctx->strm.avail_in = 0;
    return bp_bz2_comp_run(ctx, NULL, 0, BZ_FINISH);
}

int32_t bp_bz2_decompress(uint64_t handle, const uint8_t *data, size_t len,
                          int64_t max_length) {
    if (!handle) {
        return BP_BZ2_ERR_PARAM;
    }
    bp_bz2_ctx_t *ctx = (bp_bz2_ctx_t *)(uintptr_t)handle;
    ctx->out_len = 0;
    if (ctx->eof) {
        return BP_BZ2_ERR_EOF;
    }

    if (ctx->failed) {
        return BP_BZ2_ERR_FAILED;
    }

    /* Combine any parked input with incoming data. */
    size_t parked_rem = ctx->in_len - ctx->in_off;
    const uint8_t *src = NULL;
    size_t src_len = 0;

    if (parked_rem > 0) {
        if (len > 0) {
            if (bp_bz2_park_set(ctx, ctx->in_buf + ctx->in_off, parked_rem,
                                data, len) != BP_BZ2_OK) {
                return BP_BZ2_ERR_MEM;
            }
        }
        src = ctx->in_buf + ctx->in_off;
        src_len = ctx->in_len - ctx->in_off;
    } else {
        src = data;
        src_len = len;
    }

    size_t pos = 0;
    ctx->strm.next_in = NULL;
    ctx->strm.avail_in = 0;

    for (;;) {
        size_t avail_out = 0;
        if (max_length == 0) {
            ctx->strm.next_out = (char *)ctx->out_buf;
            ctx->strm.avail_out = 0;
        } else {
            size_t want_out;
            if (max_length > 0) {
                size_t cap = (size_t)max_length;
                if (ctx->out_len >= cap) {
                    break;
                }
                want_out = cap - ctx->out_len;
                if (want_out > 65536) {
                    want_out = 65536;
                }
            } else {
                want_out = (ctx->out_len == 0) ? 16384 : 65536;
            }
            if (bp_bz2_out_grow(ctx, want_out) != BP_BZ2_OK) {
                return BP_BZ2_ERR_MEM;
            }
            avail_out = ctx->out_cap - ctx->out_len;
            if (max_length > 0) {
                size_t rem_cap = (size_t)max_length - ctx->out_len;
                if (avail_out > rem_cap) {
                    avail_out = rem_cap;
                }
            }
            if (avail_out > (size_t)UINT_MAX) {
                avail_out = (size_t)UINT_MAX;
            }
            ctx->strm.next_out = (char *)(ctx->out_buf + ctx->out_len);
            ctx->strm.avail_out = (unsigned int)avail_out;
        }

        if (ctx->strm.avail_in == 0 && pos < src_len) {
            size_t rem = src_len - pos;
            unsigned int feed = (rem > (size_t)UINT_MAX)
                ? UINT_MAX : (unsigned int)rem;
            ctx->strm.next_in = (char *)(src + pos);
            ctx->strm.avail_in = feed;
            pos += feed;
        }

        unsigned int before_in = ctx->strm.avail_in;
        unsigned int before_out = ctx->strm.avail_out;
        int ret = BZ2_bzDecompress(&ctx->strm);
        ctx->out_len += (size_t)(before_out - ctx->strm.avail_out);

        if (ret == BZ_STREAM_END) {
            ctx->eof = 1;
            ctx->needs_input = 0;
            /* Unconsumed input becomes unused_data. */
            size_t unconsumed_in = (size_t)ctx->strm.avail_in;
            size_t tail_after_pos = src_len - pos;
            const uint8_t *p1 = (const uint8_t *)ctx->strm.next_in;
            const uint8_t *p2 = (tail_after_pos > 0) ? (src + pos) : NULL;
            if (bp_bz2_park_set(ctx, p1, unconsumed_in,
                                p2, tail_after_pos) != BP_BZ2_OK) {
                return BP_BZ2_ERR_MEM;
            }
            return BP_BZ2_OK;
        }
        if (ret != BZ_OK) {
            /* libbz2 must never be re-entered after a decoder error. */
            ctx->failed = 1;
            ctx->needs_input = 0;
            ctx->in_off = 0;
            ctx->in_len = 0;
            return bp_bz2_map_err(ret);
        }

        if (max_length == 0) {
            if (ctx->strm.avail_in == 0 && pos < src_len) {
                continue;
            }
            if (ctx->strm.avail_in < before_in && ctx->strm.avail_in > 0) {
                continue;
            }
            break;
        }
        if (max_length > 0 && ctx->out_len >= (size_t)max_length) {
            break;
        }
        if (ctx->strm.avail_in == 0 && pos == src_len) {
            /* No more input to feed. If libbz2 filled our entire output chunk,
             * call it again to drain any internally buffered decompressed data
             * when unbounded (or until capped). */
            if (ctx->strm.avail_out == 0) {
                continue;
            }
            break;
        }
    }

    /* Not EOF: park any unconsumed input and compute needs_input. */
    size_t unconsumed_in = (size_t)ctx->strm.avail_in;
    size_t tail_after_pos = src_len - pos;
    const uint8_t *p1 = (const uint8_t *)ctx->strm.next_in;
    const uint8_t *p2 = (tail_after_pos > 0) ? (src + pos) : NULL;
    if (bp_bz2_park_set(ctx, p1, unconsumed_in,
                        p2, tail_after_pos) != BP_BZ2_OK) {
        return BP_BZ2_ERR_MEM;
    }

    size_t rem_parked = ctx->in_len - ctx->in_off;
    if (max_length > 0 && ctx->out_len >= (size_t)max_length) {
        /* Output filled to cap: codec may still hold internal bytes. */
        ctx->needs_input = 0;
    } else if (rem_parked > 0) {
        ctx->needs_input = 0;
    } else {
        ctx->needs_input = 1;
    }
    return BP_BZ2_OK;
}

uint64_t bp_bz2_out_len(uint64_t handle) {
    if (!handle) return 0;
    bp_bz2_ctx_t *ctx = (bp_bz2_ctx_t *)(uintptr_t)handle;
    return (uint64_t)ctx->out_len;
}

void bp_bz2_copy_out(uint64_t handle, uint8_t *dst, size_t len) {
    if (!handle || !dst || len == 0) return;
    bp_bz2_ctx_t *ctx = (bp_bz2_ctx_t *)(uintptr_t)handle;
    size_t n = (len < ctx->out_len) ? len : ctx->out_len;
    if (n > 0 && ctx->out_buf) {
        memcpy(dst, ctx->out_buf, n);
    }
}

uint64_t bp_bz2_unused_len(uint64_t handle) {
    if (!handle) return 0;
    bp_bz2_ctx_t *ctx = (bp_bz2_ctx_t *)(uintptr_t)handle;
    if (!ctx->eof) return 0;
    return (uint64_t)(ctx->in_len - ctx->in_off);
}

void bp_bz2_copy_unused(uint64_t handle, uint8_t *dst, size_t len) {
    if (!handle || !dst || len == 0) return;
    bp_bz2_ctx_t *ctx = (bp_bz2_ctx_t *)(uintptr_t)handle;
    if (!ctx->eof) return;
    size_t rem = ctx->in_len - ctx->in_off;
    size_t n = (len < rem) ? len : rem;
    if (n > 0 && ctx->in_buf) {
        memcpy(dst, ctx->in_buf + ctx->in_off, n);
    }
}

int32_t bp_bz2_eof(uint64_t handle) {
    if (!handle) return 0;
    bp_bz2_ctx_t *ctx = (bp_bz2_ctx_t *)(uintptr_t)handle;
    return ctx->eof ? 1 : 0;
}

int32_t bp_bz2_needs_input(uint64_t handle) {
    if (!handle) return 1;
    bp_bz2_ctx_t *ctx = (bp_bz2_ctx_t *)(uintptr_t)handle;
    return ctx->needs_input ? 1 : 0;
}
