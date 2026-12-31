#include <limits.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <zlib.h>

#define BP_ZLIB_OK        0
#define BP_ZLIB_ERR_ZLIB  1
#define BP_ZLIB_ERR_MEM   2
#define BP_ZLIB_ERR_PARAM 3
#define BP_ZLIB_ERR_EOF   4

#define BP_ZLIB_CHUNK 16384u

typedef struct {
    z_stream strm;
    int is_comp;
    int is_zdecomp;
    int active;
    int eof;
    int needs_input;
    int wbits;

    uint8_t *zdict;
    size_t zdict_len;

    /* For decompressobj: unconsumed_tail.
     * For _ZlibDecompressor: parked unconsumed input buffer. */
    uint8_t *tail_buf;
    size_t tail_cap;
    size_t tail_off;
    size_t tail_len;

    /* Trailing bytes past Z_STREAM_END (unused_data). */
    uint8_t *unused_buf;
    size_t unused_cap;
    size_t unused_len;

    /* Staging output buffer populated by compress/flush/decompress. */
    uint8_t *out_buf;
    size_t out_cap;
    size_t out_len;

    int last_zerr;
    char last_msg[192];
} bp_zlib_ctx_t;

static void bp_zlib_set_err(bp_zlib_ctx_t *ctx, int zerr, const char *what) {
    ctx->last_zerr = zerr;
    const char *detail = ctx->strm.msg;
    if (!detail) {
        switch (zerr) {
            case Z_BUF_ERROR:
                detail = "incomplete or truncated stream";
                break;
            case Z_STREAM_ERROR:
                detail = "inconsistent stream state";
                break;
            case Z_DATA_ERROR:
                detail = "invalid input data";
                break;
            case Z_NEED_DICT:
                detail = "preset dictionary required";
                break;
            case Z_MEM_ERROR:
                detail = "out of memory";
                break;
            default:
                detail = "zlib error";
                break;
        }
    }
    snprintf(ctx->last_msg, sizeof(ctx->last_msg),
             "Error %d while %s: %s", zerr, what, detail);
}

static int bp_buf_grow(uint8_t **buf, size_t *cap, size_t cur_len,
                       size_t need_more) {
    if (need_more > SIZE_MAX - cur_len) {
        return BP_ZLIB_ERR_MEM;
    }
    size_t req = cur_len + need_more;
    if (req <= *cap) {
        return BP_ZLIB_OK;
    }
    size_t ncap = *cap ? *cap : BP_ZLIB_CHUNK;
    while (ncap < req) {
        if (ncap > SIZE_MAX / 2) {
            ncap = req;
            break;
        }
        ncap *= 2;
    }
    uint8_t *p = (uint8_t *)realloc(*buf, ncap);
    if (!p) {
        return BP_ZLIB_ERR_MEM;
    }
    *buf = p;
    *cap = ncap;
    return BP_ZLIB_OK;
}

static int bp_zlib_tail_set(bp_zlib_ctx_t *ctx, const uint8_t *p1, size_t n1,
                            const uint8_t *p2, size_t n2) {
    if (n1 > SIZE_MAX - n2) {
        return BP_ZLIB_ERR_MEM;
    }
    size_t total = n1 + n2;
    if (total == 0) {
        ctx->tail_off = 0;
        ctx->tail_len = 0;
        return BP_ZLIB_OK;
    }
    if (total > ctx->tail_cap) {
        uint8_t *nb = (uint8_t *)malloc(total);
        if (!nb) {
            return BP_ZLIB_ERR_MEM;
        }
        if (n1 > 0) memcpy(nb, p1, n1);
        if (n2 > 0) memcpy(nb + n1, p2, n2);
        free(ctx->tail_buf);
        ctx->tail_buf = nb;
        ctx->tail_cap = total;
        ctx->tail_off = 0;
        ctx->tail_len = total;
        return BP_ZLIB_OK;
    }
    if (n1 > 0 && p1 != ctx->tail_buf) {
        memmove(ctx->tail_buf, p1, n1);
    }
    if (n2 > 0) {
        memmove(ctx->tail_buf + n1, p2, n2);
    }
    ctx->tail_off = 0;
    ctx->tail_len = total;
    return BP_ZLIB_OK;
}

static int bp_zlib_unused_append(bp_zlib_ctx_t *ctx, const uint8_t *p,
                                 size_t n) {
    if (n == 0) {
        return BP_ZLIB_OK;
    }
    int rc = bp_buf_grow(&ctx->unused_buf, &ctx->unused_cap,
                         ctx->unused_len, n);
    if (rc != BP_ZLIB_OK) {
        return rc;
    }
    memcpy(ctx->unused_buf + ctx->unused_len, p, n);
    ctx->unused_len += n;
    return BP_ZLIB_OK;
}

static int bp_zlib_set_dict_raw(z_stream *strm, int is_comp,
                                const uint8_t *dict, size_t len) {
    if (len == 0) {
        return Z_OK;
    }
    const uint8_t *src = dict;
    size_t use = len;
    if (use > (size_t)UINT_MAX) {
        src += (use - (size_t)UINT_MAX);
        use = (size_t)UINT_MAX;
    }
    if (is_comp) {
        return deflateSetDictionary(strm, src, (uInt)use);
    }
    return inflateSetDictionary(strm, src, (uInt)use);
}

uint64_t bp_zlib_version(uint8_t *dst, size_t cap) {
    const char *v = zlibVersion();
    size_t n = strlen(v);
    if (dst && cap > 0) {
        size_t copy = n < cap ? n : cap;
        memcpy(dst, v, copy);
    }
    return (uint64_t)n;
}

uint32_t bp_zlib_crc32(uint32_t seed, const uint8_t *data, size_t len) {
    uLong crc = (uLong)seed;
    size_t off = 0;
    while (off < len) {
        size_t rem = len - off;
        uInt chunk = rem > (size_t)UINT_MAX ? UINT_MAX : (uInt)rem;
        crc = crc32(crc, data + off, chunk);
        off += chunk;
    }
    return (uint32_t)(crc & 0xffffffffUL);
}

uint32_t bp_zlib_adler32(uint32_t seed, const uint8_t *data, size_t len) {
    uLong ad = (uLong)seed;
    size_t off = 0;
    while (off < len) {
        size_t rem = len - off;
        uInt chunk = rem > (size_t)UINT_MAX ? UINT_MAX : (uInt)rem;
        ad = adler32(ad, data + off, chunk);
        off += chunk;
    }
    return (uint32_t)(ad & 0xffffffffUL);
}

uint64_t bp_zlib_comp_new(int32_t level, int32_t method, int32_t wbits,
                          int32_t memlevel, int32_t strategy,
                          const uint8_t *zdict, size_t zdict_len) {
    bp_zlib_ctx_t *ctx = (bp_zlib_ctx_t *)calloc(1, sizeof(bp_zlib_ctx_t));
    if (!ctx) {
        return 0;
    }
    ctx->is_comp = 1;
    ctx->wbits = (int)wbits;
    int r = deflateInit2(&ctx->strm, (int)level, (int)method, (int)wbits,
                         (int)memlevel, (int)strategy);
    if (r != Z_OK) {
        free(ctx);
        return 0;
    }
    ctx->active = 1;
    if (zdict_len > 0 && zdict) {
        int dr = bp_zlib_set_dict_raw(&ctx->strm, 1, zdict, zdict_len);
        if (dr != Z_OK) {
            deflateEnd(&ctx->strm);
            free(ctx);
            return 0;
        }
    }
    return (uint64_t)(uintptr_t)ctx;
}

uint64_t bp_zlib_decomp_new(int32_t wbits, const uint8_t *zdict,
                            size_t zdict_len, int32_t is_zdecomp) {
    bp_zlib_ctx_t *ctx = (bp_zlib_ctx_t *)calloc(1, sizeof(bp_zlib_ctx_t));
    if (!ctx) {
        return 0;
    }
    ctx->is_comp = 0;
    ctx->is_zdecomp = is_zdecomp ? 1 : 0;
    ctx->needs_input = 1;
    ctx->wbits = (int)wbits;
    int r = inflateInit2(&ctx->strm, (int)wbits);
    if (r != Z_OK) {
        free(ctx);
        return 0;
    }
    ctx->active = 1;
    if (zdict_len > 0 && zdict) {
        ctx->zdict = (uint8_t *)malloc(zdict_len);
        if (!ctx->zdict) {
            inflateEnd(&ctx->strm);
            free(ctx);
            return 0;
        }
        memcpy(ctx->zdict, zdict, zdict_len);
        ctx->zdict_len = zdict_len;
        if (wbits < 0) {
            int dr = bp_zlib_set_dict_raw(&ctx->strm, 0, ctx->zdict,
                                          ctx->zdict_len);
            if (dr != Z_OK) {
                inflateEnd(&ctx->strm);
                free(ctx->zdict);
                free(ctx);
                return 0;
            }
        }
    }
    return (uint64_t)(uintptr_t)ctx;
}

void bp_zlib_free(uint64_t handle) {
    if (!handle) {
        return;
    }
    bp_zlib_ctx_t *ctx = (bp_zlib_ctx_t *)(uintptr_t)handle;
    if (ctx->active) {
        if (ctx->is_comp) {
            deflateEnd(&ctx->strm);
        } else {
            inflateEnd(&ctx->strm);
        }
        ctx->active = 0;
    }
    free(ctx->zdict);
    free(ctx->tail_buf);
    free(ctx->unused_buf);
    free(ctx->out_buf);
    free(ctx);
}

int32_t bp_zlib_comp_compress(uint64_t handle, const uint8_t *data,
                              size_t len) {
    bp_zlib_ctx_t *ctx = (bp_zlib_ctx_t *)(uintptr_t)handle;
    ctx->out_len = 0;
    if (!ctx->active) {
        bp_zlib_set_err(ctx, Z_STREAM_ERROR, "compressing data");
        return BP_ZLIB_ERR_ZLIB;
    }
    if (len == 0) {
        return BP_ZLIB_OK;
    }
    size_t off = 0;
    while (off < len) {
        size_t rem = len - off;
        uInt chunk = rem > (size_t)UINT_MAX ? UINT_MAX : (uInt)rem;
        ctx->strm.next_in = (Bytef *)(uintptr_t)(data + off);
        ctx->strm.avail_in = chunk;
        while (ctx->strm.avail_in > 0) {
            int rc = bp_buf_grow(&ctx->out_buf, &ctx->out_cap,
                                 ctx->out_len, BP_ZLIB_CHUNK);
            if (rc != BP_ZLIB_OK) {
                return rc;
            }
            size_t avail = ctx->out_cap - ctx->out_len;
            uInt out_chunk = avail > (size_t)UINT_MAX ? UINT_MAX : (uInt)avail;
            ctx->strm.next_out = ctx->out_buf + ctx->out_len;
            ctx->strm.avail_out = out_chunk;
            int r = deflate(&ctx->strm, Z_NO_FLUSH);
            size_t produced = (size_t)(out_chunk - ctx->strm.avail_out);
            ctx->out_len += produced;
            if (r != Z_OK && r != Z_BUF_ERROR) {
                bp_zlib_set_err(ctx, r, "compressing data");
                return r == Z_MEM_ERROR ? BP_ZLIB_ERR_MEM : BP_ZLIB_ERR_ZLIB;
            }
        }
        off += chunk;
    }
    return BP_ZLIB_OK;
}

int32_t bp_zlib_comp_flush(uint64_t handle, int32_t mode) {
    bp_zlib_ctx_t *ctx = (bp_zlib_ctx_t *)(uintptr_t)handle;
    ctx->out_len = 0;
    if (mode == Z_NO_FLUSH) {
        return BP_ZLIB_OK;
    }
    if (!ctx->active) {
        bp_zlib_set_err(ctx, Z_STREAM_ERROR, "finishing compression");
        return BP_ZLIB_ERR_ZLIB;
    }
    ctx->strm.next_in = Z_NULL;
    ctx->strm.avail_in = 0;
    for (;;) {
        int rc = bp_buf_grow(&ctx->out_buf, &ctx->out_cap,
                             ctx->out_len, BP_ZLIB_CHUNK);
        if (rc != BP_ZLIB_OK) {
            return rc;
        }
        size_t avail = ctx->out_cap - ctx->out_len;
        uInt out_chunk = avail > (size_t)UINT_MAX ? UINT_MAX : (uInt)avail;
        ctx->strm.next_out = ctx->out_buf + ctx->out_len;
        ctx->strm.avail_out = out_chunk;
        int r = deflate(&ctx->strm, (int)mode);
        size_t produced = (size_t)(out_chunk - ctx->strm.avail_out);
        ctx->out_len += produced;
        if (r == Z_STREAM_END) {
            break;
        }
        if (r == Z_BUF_ERROR) {
            if (mode == Z_FINISH) {
                bp_zlib_set_err(ctx, r, "finishing compression");
                return BP_ZLIB_ERR_ZLIB;
            }
            break;
        }
        if (r != Z_OK) {
            bp_zlib_set_err(ctx, r, "finishing compression");
            return r == Z_MEM_ERROR ? BP_ZLIB_ERR_MEM : BP_ZLIB_ERR_ZLIB;
        }
        if (ctx->strm.avail_out > 0 && mode != Z_FINISH) {
            break;
        }
    }
    if (mode == Z_FINISH) {
        deflateEnd(&ctx->strm);
        ctx->active = 0;
    }
    return BP_ZLIB_OK;
}

uint64_t bp_zlib_comp_copy(uint64_t handle) {
    bp_zlib_ctx_t *src = (bp_zlib_ctx_t *)(uintptr_t)handle;
    if (!src || !src->active || !src->is_comp) {
        return 0;
    }
    bp_zlib_ctx_t *dst = (bp_zlib_ctx_t *)calloc(1, sizeof(bp_zlib_ctx_t));
    if (!dst) {
        return 0;
    }
    dst->is_comp = 1;
    dst->wbits = src->wbits;
    int r = deflateCopy(&dst->strm, &src->strm);
    if (r != Z_OK) {
        free(dst);
        return 0;
    }
    dst->active = 1;
    return (uint64_t)(uintptr_t)dst;
}

static int bp_zlib_inflate_run(bp_zlib_ctx_t *ctx, const uint8_t *in_ptr,
                               size_t in_len, int64_t max_length,
                               int flush_mode, size_t *consumed_out,
                               int *hit_end_out) {
    int capped = max_length > 0;
    size_t cap_limit = capped ? (size_t)max_length : 0;
    size_t off = 0;
    *hit_end_out = 0;

    for (;;) {
        if (capped && ctx->out_len >= cap_limit) {
            break;
        }
        size_t need = BP_ZLIB_CHUNK;
        if (capped) {
            size_t rem_out = cap_limit - ctx->out_len;
            if (rem_out < need) {
                need = rem_out;
            }
        }
        int rc = bp_buf_grow(&ctx->out_buf, &ctx->out_cap, ctx->out_len, need);
        if (rc != BP_ZLIB_OK) {
            *consumed_out = off;
            return rc;
        }
        size_t avail = ctx->out_cap - ctx->out_len;
        if (capped && avail > cap_limit - ctx->out_len) {
            avail = cap_limit - ctx->out_len;
        }
        uInt out_chunk = avail > (size_t)UINT_MAX ? UINT_MAX : (uInt)avail;

        size_t rem_in = in_len - off;
        uInt in_chunk = rem_in > (size_t)UINT_MAX ? UINT_MAX : (uInt)rem_in;
        ctx->strm.next_in = in_chunk > 0
            ? (Bytef *)(uintptr_t)(in_ptr + off) : Z_NULL;
        ctx->strm.avail_in = in_chunk;
        ctx->strm.next_out = ctx->out_buf + ctx->out_len;
        ctx->strm.avail_out = out_chunk;

        int r = inflate(&ctx->strm, flush_mode);
        size_t in_used = (size_t)(in_chunk - ctx->strm.avail_in);
        size_t out_used = (size_t)(out_chunk - ctx->strm.avail_out);
        off += in_used;
        ctx->out_len += out_used;

        if (r == Z_NEED_DICT) {
            if (ctx->zdict_len > 0 && ctx->zdict) {
                int dr = bp_zlib_set_dict_raw(&ctx->strm, 0, ctx->zdict,
                                              ctx->zdict_len);
                if (dr != Z_OK) {
                    bp_zlib_set_err(ctx, dr, "decompressing data");
                    *consumed_out = off;
                    return BP_ZLIB_ERR_ZLIB;
                }
                continue;
            }
            bp_zlib_set_err(ctx, r, "decompressing data");
            *consumed_out = off;
            return BP_ZLIB_ERR_ZLIB;
        }
        if (r == Z_STREAM_END) {
            *hit_end_out = 1;
            break;
        }
        if (r == Z_BUF_ERROR) {
            if (out_used == 0 && (in_used == 0 || off >= in_len)) {
                break;
            }
            continue;
        }
        if (r != Z_OK) {
            bp_zlib_set_err(ctx, r, "decompressing data");
            *consumed_out = off;
            return r == Z_MEM_ERROR ? BP_ZLIB_ERR_MEM : BP_ZLIB_ERR_ZLIB;
        }
        if (off >= in_len && ctx->strm.avail_out > 0) {
            break;
        }
    }
    *consumed_out = off;
    return BP_ZLIB_OK;
}

/* Decompresses `data` into the output buffer of the context, up to
 * `max_length` bytes if that is positive. Serves both decompressobj and
 * _ZlibDecompressor, which differ in who keeps the input that is left. */
int32_t bp_zlib_decomp_decompress(uint64_t handle, const uint8_t *data,
                                  size_t len, int64_t max_length) {
    bp_zlib_ctx_t *ctx = (bp_zlib_ctx_t *)(uintptr_t)handle;
    ctx->out_len = 0;

    if (!ctx->active) {
        bp_zlib_set_err(ctx, Z_STREAM_ERROR, "decompressing data");
        return BP_ZLIB_ERR_ZLIB;
    }
    if (ctx->eof) {
        if (ctx->is_zdecomp) {
            return BP_ZLIB_ERR_EOF;
        }
        ctx->tail_off = 0;
        ctx->tail_len = 0;
        return bp_zlib_unused_append(ctx, data, len);
    }

    /* _ZlibDecompressor keeps unused input itself, and puts it in front of
     * what the next call brings. */
    if (ctx->is_zdecomp) {
        if (max_length == 0) {
            const uint8_t *prev = ctx->tail_len > 0
                ? (ctx->tail_buf + ctx->tail_off) : NULL;
            int prc = bp_zlib_tail_set(ctx, prev, ctx->tail_len, data, len);
            if (prc != BP_ZLIB_OK) {
                return prc;
            }
            if (ctx->tail_len > 0) {
                ctx->needs_input = 0;
            }
            return BP_ZLIB_OK;
        }
        const uint8_t *in_ptr = data;
        size_t in_len = len;
        if (ctx->tail_len > 0) {
            int prc = bp_zlib_tail_set(ctx, ctx->tail_buf + ctx->tail_off,
                                       ctx->tail_len, data, len);
            if (prc != BP_ZLIB_OK) {
                return prc;
            }
            in_ptr = ctx->tail_buf;
            in_len = ctx->tail_len;
        }
        size_t consumed = 0;
        int hit_end = 0;
        int rc = bp_zlib_inflate_run(ctx, in_ptr, in_len, max_length,
                                     Z_SYNC_FLUSH, &consumed, &hit_end);
        size_t rem = in_len - consumed;
        if (hit_end) {
            /* What follows the end of the stream is unused_data. */
            ctx->eof = 1;
            ctx->needs_input = 0;
            if (rem > 0) {
                int urc = bp_zlib_unused_append(ctx, in_ptr + consumed, rem);
                if (urc != BP_ZLIB_OK) {
                    return urc;
                }
            }
            ctx->tail_off = 0;
            ctx->tail_len = 0;
        } else if (rc == BP_ZLIB_OK) {
            if (in_ptr == ctx->tail_buf) {
                ctx->tail_off = consumed;
                ctx->tail_len = rem;
            } else {
                const uint8_t *rem_ptr = rem > 0 ? (in_ptr + consumed) : NULL;
                int prc = bp_zlib_tail_set(ctx, rem_ptr, rem, NULL, 0);
                if (prc != BP_ZLIB_OK) {
                    return prc;
                }
            }
            int capped_hit = (max_length > 0 && ctx->out_len >= (size_t)max_length);
            ctx->needs_input = (!capped_hit && ctx->tail_len == 0) ? 1 : 0;
        }
        return rc;
    }

    /* Standard zlib.decompressobj(): caller passes input explicitly; unconsumed
     * bytes are exposed via unconsumed_tail (cleared if all consumed or EOF). */
    size_t consumed = 0;
    int hit_end = 0;
    int rc = bp_zlib_inflate_run(ctx, data, len, max_length, Z_SYNC_FLUSH,
                                 &consumed, &hit_end);
    size_t rem = len - consumed;
    if (hit_end) {
        ctx->eof = 1;
        ctx->tail_off = 0;
        ctx->tail_len = 0;
        if (rem > 0) {
            int urc = bp_zlib_unused_append(ctx, data + consumed, rem);
            if (urc != BP_ZLIB_OK) {
                return urc;
            }
        }
    } else if (rc == BP_ZLIB_OK) {
        const uint8_t *rem_ptr = rem > 0 ? (data + consumed) : NULL;
        int prc = bp_zlib_tail_set(ctx, rem_ptr, rem, NULL, 0);
        if (prc != BP_ZLIB_OK) {
            return prc;
        }
    }
    return rc;
}

int32_t bp_zlib_decomp_flush(uint64_t handle) {
    bp_zlib_ctx_t *ctx = (bp_zlib_ctx_t *)(uintptr_t)handle;
    ctx->out_len = 0;
    if (!ctx->active) {
        return BP_ZLIB_OK;
    }
    const uint8_t *in_ptr = ctx->tail_len > 0
        ? (ctx->tail_buf + ctx->tail_off) : NULL;
    size_t in_len = ctx->tail_len;
    size_t consumed = 0;
    int hit_end = 0;
    int rc = bp_zlib_inflate_run(ctx, in_ptr, in_len, 0, Z_FINISH,
                                 &consumed, &hit_end);
    if (rc != BP_ZLIB_OK) {
        return rc;
    }
    size_t rem = in_len - consumed;
    if (hit_end) {
        ctx->eof = 1;
        if (rem > 0) {
            int urc = bp_zlib_unused_append(ctx, in_ptr + consumed, rem);
            if (urc != BP_ZLIB_OK) {
                return urc;
            }
        }
        ctx->tail_off = 0;
        ctx->tail_len = 0;
        inflateEnd(&ctx->strm);
        ctx->active = 0;
    } else {
        ctx->tail_off += consumed;
        ctx->tail_len = rem;
    }
    return BP_ZLIB_OK;
}

uint64_t bp_zlib_decomp_copy(uint64_t handle) {
    bp_zlib_ctx_t *src = (bp_zlib_ctx_t *)(uintptr_t)handle;
    if (!src || !src->active || src->is_comp) {
        return 0;
    }
    bp_zlib_ctx_t *dst = (bp_zlib_ctx_t *)calloc(1, sizeof(bp_zlib_ctx_t));
    if (!dst) {
        return 0;
    }
    dst->is_comp = 0;
    dst->is_zdecomp = src->is_zdecomp;
    dst->eof = src->eof;
    dst->needs_input = src->needs_input;
    dst->wbits = src->wbits;
    int r = inflateCopy(&dst->strm, &src->strm);
    if (r != Z_OK) {
        free(dst);
        return 0;
    }
    dst->active = 1;
    if (src->zdict_len > 0 && src->zdict) {
        dst->zdict = (uint8_t *)malloc(src->zdict_len);
        if (!dst->zdict) {
            bp_zlib_free((uint64_t)(uintptr_t)dst);
            return 0;
        }
        memcpy(dst->zdict, src->zdict, src->zdict_len);
        dst->zdict_len = src->zdict_len;
    }
    if (src->tail_len > 0) {
        if (bp_zlib_tail_set(dst, src->tail_buf + src->tail_off,
                             src->tail_len, NULL, 0) != BP_ZLIB_OK) {
            bp_zlib_free((uint64_t)(uintptr_t)dst);
            return 0;
        }
    }
    if (src->unused_len > 0) {
        if (bp_zlib_unused_append(dst, src->unused_buf,
                                  src->unused_len) != BP_ZLIB_OK) {
            bp_zlib_free((uint64_t)(uintptr_t)dst);
            return 0;
        }
    }
    return (uint64_t)(uintptr_t)dst;
}

uint64_t bp_zlib_out_len(uint64_t handle) {
    bp_zlib_ctx_t *ctx = (bp_zlib_ctx_t *)(uintptr_t)handle;
    return (uint64_t)ctx->out_len;
}

void bp_zlib_copy_out(uint64_t handle, uint8_t *dst, size_t len) {
    bp_zlib_ctx_t *ctx = (bp_zlib_ctx_t *)(uintptr_t)handle;
    size_t n = len < ctx->out_len ? len : ctx->out_len;
    if (n > 0) {
        memcpy(dst, ctx->out_buf, n);
    }
    ctx->out_len = 0;
}

uint64_t bp_zlib_tail_len(uint64_t handle) {
    bp_zlib_ctx_t *ctx = (bp_zlib_ctx_t *)(uintptr_t)handle;
    return (uint64_t)ctx->tail_len;
}

void bp_zlib_copy_tail(uint64_t handle, uint8_t *dst, size_t len) {
    bp_zlib_ctx_t *ctx = (bp_zlib_ctx_t *)(uintptr_t)handle;
    size_t n = len < ctx->tail_len ? len : ctx->tail_len;
    if (n > 0) {
        memcpy(dst, ctx->tail_buf + ctx->tail_off, n);
    }
}

uint64_t bp_zlib_unused_len(uint64_t handle) {
    bp_zlib_ctx_t *ctx = (bp_zlib_ctx_t *)(uintptr_t)handle;
    return (uint64_t)ctx->unused_len;
}

void bp_zlib_copy_unused(uint64_t handle, uint8_t *dst, size_t len) {
    bp_zlib_ctx_t *ctx = (bp_zlib_ctx_t *)(uintptr_t)handle;
    size_t n = len < ctx->unused_len ? len : ctx->unused_len;
    if (n > 0) {
        memcpy(dst, ctx->unused_buf, n);
    }
}

int32_t bp_zlib_eof(uint64_t handle) {
    bp_zlib_ctx_t *ctx = (bp_zlib_ctx_t *)(uintptr_t)handle;
    return ctx->eof;
}

int32_t bp_zlib_needs_input(uint64_t handle) {
    bp_zlib_ctx_t *ctx = (bp_zlib_ctx_t *)(uintptr_t)handle;
    return ctx->needs_input;
}

uint64_t bp_zlib_err_msg(uint64_t handle, uint8_t *dst, size_t cap) {
    bp_zlib_ctx_t *ctx = (bp_zlib_ctx_t *)(uintptr_t)handle;
    size_t n = strlen(ctx->last_msg);
    if (dst && cap > 0) {
        size_t copy = n < cap ? n : cap;
        memcpy(dst, ctx->last_msg, copy);
    }
    return (uint64_t)n;
}
