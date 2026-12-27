/* Strict C11 CJK multibyte codec engine for bpython (_multibytecodec +
 * _codecs_{cn,jp,kr,tw,hk,iso2022}), matching CPython 3.12 semantics. */
#include <stddef.h>
#include <stdint.h>
#include <string.h>

#include "cjk_tables.h"

enum {
    CJK_GB2312 = 0,
    CJK_GBK = 1,
    CJK_GB18030 = 2,
    CJK_HZ = 3,
    CJK_CP932 = 4,
    CJK_SHIFT_JIS = 5,
    CJK_SHIFT_JIS_2004 = 6,
    CJK_SHIFT_JISX0213 = 7,
    CJK_EUC_JP = 8,
    CJK_EUC_JIS_2004 = 9,
    CJK_EUC_JISX0213 = 10,
    CJK_CP949 = 11,
    CJK_EUC_KR = 12,
    CJK_JOHAB = 13,
    CJK_BIG5 = 14,
    CJK_CP950 = 15,
    CJK_BIG5HKSCS = 16,
    CJK_ISO2022_KR = 17,
    CJK_ISO2022_JP = 18,
    CJK_ISO2022_JP_1 = 19,
    CJK_ISO2022_JP_2 = 20,
    CJK_ISO2022_JP_2004 = 21,
    CJK_ISO2022_JP_3 = 22,
    CJK_ISO2022_JP_EXT = 23,
};

#define ARRLEN(a) (sizeof(a) / sizeof((a)[0]))

/* ---- binary search helpers -------------------------------------------- */

static int32_t find_kv16(const cjk_kv16_t *t, size_t n, uint16_t key) {
    size_t lo = 0, hi = n;
    while (lo < hi) {
        size_t mid = lo + (hi - lo) / 2;
        if (t[mid].k < key) { lo = mid + 1; }
        else if (t[mid].k > key) { hi = mid; }
        else { return (int32_t)t[mid].v; }
    }
    return -1;
}

static int64_t find_d32(const cjk_d32_t *t, size_t n, uint16_t key) {
    size_t lo = 0, hi = n;
    while (lo < hi) {
        size_t mid = lo + (hi - lo) / 2;
        if (t[mid].k < key) { lo = mid + 1; }
        else if (t[mid].k > key) { hi = mid; }
        else { return (int64_t)t[mid].v; }
    }
    return -1;
}

static int32_t find_e32(const cjk_e32_t *t, size_t n, uint32_t key) {
    size_t lo = 0, hi = n;
    while (lo < hi) {
        size_t mid = lo + (hi - lo) / 2;
        if (t[mid].k < key) { lo = mid + 1; }
        else if (t[mid].k > key) { hi = mid; }
        else { return (int32_t)t[mid].v; }
    }
    return -1;
}

static const cjk_pair_t g_hkscs_pairs[4] = {
    {0x8862u, 0x00CAu, 0x0304u},
    {0x8864u, 0x00CAu, 0x030Cu},
    {0x88A3u, 0x00EAu, 0x0304u},
    {0x88A5u, 0x00EAu, 0x030Cu},
};

static int find_hkscs_pair_dec(uint16_t key, uint32_t *u1, uint32_t *u2) {
    for (size_t i = 0; i < ARRLEN(g_hkscs_pairs); i++) {
        if (g_hkscs_pairs[i].k == key) {
            *u1 = g_hkscs_pairs[i].u1;
            *u2 = g_hkscs_pairs[i].u2;
            return 1;
        }
    }
    return 0;
}

static int32_t find_hkscs_pair_enc(uint32_t u1, uint32_t u2) {
    for (size_t i = 0; i < ARRLEN(g_hkscs_pairs); i++) {
        if (g_hkscs_pairs[i].u1 == u1 && g_hkscs_pairs[i].u2 == u2) {
            return (int32_t)g_hkscs_pairs[i].k;
        }
    }
    return -1;
}

/* EUC-KR 8-byte KS X 1001 Hangul Jamo composition tables. */
static const uint8_t g_euckr_leads[19] = {
    0xA1, 0xA2, 0xA4, 0xA7, 0xA8, 0xA9, 0xB1, 0xB2, 0xB3, 0xB5,
    0xB6, 0xB7, 0xB8, 0xB9, 0xBA, 0xBB, 0xBC, 0xBD, 0xBE
};
static const uint8_t g_euckr_tails[28] = {
    0xD4,
    0xA1, 0xA2, 0xA3, 0xA4, 0xA5, 0xA6, 0xA7, 0xA9, 0xAA, 0xAB,
    0xAC, 0xAD, 0xAE, 0xAF, 0xB0, 0xB1, 0xB2, 0xB4, 0xB5, 0xB6,
    0xB7, 0xB8, 0xBA, 0xBB, 0xBC, 0xBD, 0xBE
};

static int euckr_lead_idx(uint8_t b) {
    for (int i = 0; i < 19; i++) {
        if (g_euckr_leads[i] == b) { return i; }
    }
    return -1;
}

static int euckr_tail_idx(uint8_t b) {
    for (int i = 0; i < 28; i++) {
        if (g_euckr_tails[i] == b) { return i; }
    }
    return -1;
}

static int find_jis213_pair_dec(uint16_t key, uint32_t *u1, uint32_t *u2) {
    for (size_t i = 0; i < ARRLEN(g_jis0213_pairs); i++) {
        if (g_jis0213_pairs[i].k == key) {
            *u1 = g_jis0213_pairs[i].u1;
            *u2 = g_jis0213_pairs[i].u2;
            return 1;
        }
    }
    return 0;
}

static int is_jis213_pair_first(uint32_t u) {
    for (size_t i = 0; i < ARRLEN(g_jis0213_pairs); i++) {
        if (g_jis0213_pairs[i].u1 == u) { return 1; }
    }
    return 0;
}

static int32_t find_jis213_pair_enc(uint32_t u1, uint32_t u2) {
    for (size_t i = 0; i < ARRLEN(g_jis0213_pairs); i++) {
        if (g_jis0213_pairs[i].u1 == u1 && g_jis0213_pairs[i].u2 == u2) {
            return (int32_t)g_jis0213_pairs[i].k;
        }
    }
    return -1;
}

/* ---- Shift-JIS <-> 7-bit JIS ku/ten conversion ------------------------ */

static int sjis_to_jis(uint8_t s1, uint8_t s2, int allow_p2, uint16_t *out,
    int *plane) {
    if (!((s2 >= 0x40 && s2 <= 0x7E) || (s2 >= 0x80 && s2 <= 0xFC))) {
        return 0;
    }
    if ((s1 >= 0x81 && s1 <= 0x9F) || (s1 >= 0xE0 && s1 <= 0xEF)) {
        uint8_t c1 = (uint8_t)((s1 < 0xA0)
            ? ((s1 - 0x81) * 2 + 0x21)
            : ((s1 - 0xE0) * 2 + 0x5F));
        uint8_t c2;
        if (s2 >= 0x9F) {
            c1++;
            c2 = (uint8_t)(s2 - 0x9F + 0x21);
        } else {
            c2 = (uint8_t)(s2 - ((s2 >= 0x80) ? 0x41 : 0x40) + 0x21);
        }
        *out = (uint16_t)(((uint16_t)c1 << 8) | c2);
        *plane = 1;
        return 1;
    }
    if (allow_p2 && s1 >= 0xF0 && s1 <= 0xFC) {
        static const uint8_t p2_even[13] = {
            0x21, 0x23, 0x25, 0x2D, 0x2F, 0x6F, 0x71,
            0x73, 0x75, 0x77, 0x79, 0x7B, 0x7D
        };
        static const uint8_t p2_odd[13] = {
            0x28, 0x24, 0x2C, 0x2E, 0x6E, 0x70, 0x72,
            0x74, 0x76, 0x78, 0x7A, 0x7C, 0x7E
        };
        uint8_t c1, c2;
        if (s2 >= 0x9F) {
            c1 = p2_odd[s1 - 0xF0];
            c2 = (uint8_t)(s2 - 0x9F + 0x21);
        } else {
            c1 = p2_even[s1 - 0xF0];
            c2 = (uint8_t)(s2 - ((s2 >= 0x80) ? 0x41 : 0x40) + 0x21);
        }
        *out = (uint16_t)(((uint16_t)c1 << 8) | c2);
        *plane = 2;
        return 1;
    }
    return 0;
}

static int jis_to_sjis(uint16_t kt, int plane, uint8_t *s1, uint8_t *s2) {
    uint8_t c1 = (uint8_t)(kt >> 8);
    uint8_t c2 = (uint8_t)(kt & 0xFF);
    if (plane == 1) {
        *s1 = (uint8_t)(((c1 - 0x21) >> 1) + ((c1 <= 0x5E) ? 0x81 : 0xC1));
        if (c1 & 1) {
            *s2 = (uint8_t)(c2 + 0x1F + ((c2 >= 0x60) ? 1 : 0));
        } else {
            *s2 = (uint8_t)(c2 + 0x7E);
        }
        return 1;
    }
    if (plane == 2) {
        static const uint8_t p2_even[13] = {
            0x21, 0x23, 0x25, 0x2D, 0x2F, 0x6F, 0x71,
            0x73, 0x75, 0x77, 0x79, 0x7B, 0x7D
        };
        static const uint8_t p2_odd[13] = {
            0x28, 0x24, 0x2C, 0x2E, 0x6E, 0x70, 0x72,
            0x74, 0x76, 0x78, 0x7A, 0x7C, 0x7E
        };
        for (size_t i = 0; i < 13; i++) {
            if (p2_even[i] == c1) {
                *s1 = (uint8_t)(0xF0 + i);
                *s2 = (uint8_t)(c2 + 0x1F + ((c2 >= 0x60) ? 1 : 0));
                return 1;
            }
            if (p2_odd[i] == c1) {
                *s1 = (uint8_t)(0xF0 + i);
                *s2 = (uint8_t)(c2 + 0x7E);
                return 1;
            }
        }
    }
    return 0;
}

/* ---- GB18030 4-byte conversion ---------------------------------------- */

static int64_t gb18030_dec4(uint8_t b0, uint8_t b1, uint8_t b2, uint8_t b3) {
    uint32_t lin = ((((uint32_t)(b0 - 0x81) * 10u + (uint32_t)(b1 - 0x30))
        * 126u + (uint32_t)(b2 - 0x81)) * 10u + (uint32_t)(b3 - 0x30));
    if (lin >= 189000u) {
        uint32_t u = 0x10000u + (lin - 189000u);
        return (u <= 0x10FFFFu) ? (int64_t)u : -1;
    }
    size_t lo = 0, hi = ARRLEN(g_gb18030_bmp);
    while (lo < hi) {
        size_t mid = lo + (hi - lo) / 2;
        uint32_t l0 = g_gb18030_bmp[mid].lin0;
        uint32_t l1 = l0 + (uint32_t)(g_gb18030_bmp[mid].u1 - g_gb18030_bmp[mid].u0);
        if (lin < l0) { hi = mid; }
        else if (lin > l1) { lo = mid + 1; }
        else { return (int64_t)(g_gb18030_bmp[mid].u0 + (lin - l0)); }
    }
    return -1;
}

static int gb18030_enc4(uint32_t u, uint8_t out[4]) {
    uint32_t lin = 0;
    if (u >= 0x10000u && u <= 0x10FFFFu) {
        lin = 189000u + (u - 0x10000u);
    } else if (u < 0x10000u && !(u >= 0xD800u && u <= 0xDFFFu)) {
        size_t lo = 0, hi = ARRLEN(g_gb18030_bmp);
        int found = 0;
        while (lo < hi) {
            size_t mid = lo + (hi - lo) / 2;
            if (u < g_gb18030_bmp[mid].u0) { hi = mid; }
            else if (u > g_gb18030_bmp[mid].u1) { lo = mid + 1; }
            else {
                lin = g_gb18030_bmp[mid].lin0 + (u - g_gb18030_bmp[mid].u0);
                found = 1;
                break;
            }
        }
        if (!found) { return 0; }
    } else {
        return 0;
    }
    out[3] = (uint8_t)(0x30u + (lin % 10u)); lin /= 10u;
    out[2] = (uint8_t)(0x81u + (lin % 126u)); lin /= 126u;
    out[1] = (uint8_t)(0x30u + (lin % 10u)); lin /= 10u;
    out[0] = (uint8_t)(0x81u + lin);
    return 1;
}

/* ---- codec lookup ----------------------------------------------------- */

int32_t bp_cjk_lookup(int32_t region, const uint8_t *name, size_t nlen) {
    static const struct { int32_t reg; const char *nm; int32_t id; } tab[] = {
        {0, "gb2312", CJK_GB2312}, {0, "gbk", CJK_GBK},
        {0, "gb18030", CJK_GB18030}, {0, "hz", CJK_HZ},
        {1, "cp932", CJK_CP932}, {1, "shift_jis", CJK_SHIFT_JIS},
        {1, "shift_jis_2004", CJK_SHIFT_JIS_2004},
        {1, "shift_jisx0213", CJK_SHIFT_JISX0213},
        {1, "euc_jp", CJK_EUC_JP}, {1, "euc_jis_2004", CJK_EUC_JIS_2004},
        {1, "euc_jisx0213", CJK_EUC_JISX0213},
        {2, "cp949", CJK_CP949}, {2, "euc_kr", CJK_EUC_KR},
        {2, "johab", CJK_JOHAB},
        {3, "big5", CJK_BIG5}, {3, "cp950", CJK_CP950},
        {4, "big5hkscs", CJK_BIG5HKSCS},
        {5, "iso2022_kr", CJK_ISO2022_KR}, {5, "iso2022_jp", CJK_ISO2022_JP},
        {5, "iso2022_jp_1", CJK_ISO2022_JP_1},
        {5, "iso2022_jp_2", CJK_ISO2022_JP_2},
        {5, "iso2022_jp_2004", CJK_ISO2022_JP_2004},
        {5, "iso2022_jp_3", CJK_ISO2022_JP_3},
        {5, "iso2022_jp_ext", CJK_ISO2022_JP_EXT},
    };
    for (size_t i = 0; i < ARRLEN(tab); i++) {
        if (tab[i].reg == region && strlen(tab[i].nm) == nlen
            && memcmp(tab[i].nm, name, nlen) == 0) {
            return tab[i].id;
        }
    }
    return -1;
}

/* ---- ISO-2022 charset tags -------------------------------------------- */

enum {
    ISO_ASCII = 0,
    ISO_JISX0201_R = 1,
    ISO_JISX0201_K = 2,
    ISO_JISX0208 = 3,
    ISO_JISX0212 = 4,
    ISO_JIS2000_1 = 5,
    ISO_JIS2004_1 = 6,
    ISO_JIS2000_2 = 7,
    ISO_GB2312 = 8,
    ISO_KSX1001 = 9,
    ISO_8859_1 = 10,
    ISO_8859_7 = 11,
};

/* ISO-2022 state layout in uint64_t:
 * bits  0..7 : G0 charset (0 = ASCII)
 * bits  8..15: G1 charset (0 = none, 9 = KSX1001)
 * bits 16..23: G2 charset (0 = default/ISO8859_1 for jp_2, 10=8859-1, 11=8859-7)
 * bits 24..31: flags (bit 0 = SO shift active, bit 1 = SS2 pending)
 * bits 32..63: pending base Unicode codepoint (for JIS 0213 combining pairs)
 */

static int iso_is_2byte(uint8_t cs) {
    return cs >= ISO_JISX0208 && cs <= ISO_KSX1001;
}

static int iso_decode_2byte(uint8_t cs, uint16_t kt, uint32_t *u1,
    uint32_t *u2, int *n_out) {
    if (cs == ISO_JISX0208) {
        int32_t v = find_kv16(g_jis0208_dec, ARRLEN(g_jis0208_dec), kt);
        if (v < 0) { return 0; }
        *u1 = (uint32_t)v; *n_out = 1; return 1;
    }
    if (cs == ISO_JISX0212) {
        int32_t v = find_kv16(g_jis0212_dec, ARRLEN(g_jis0212_dec), kt);
        if (v < 0) { return 0; }
        *u1 = (uint32_t)v; *n_out = 1; return 1;
    }
    if (cs == ISO_JIS2004_1) {
        int64_t v = find_d32(g_jis2004_p1_dec, ARRLEN(g_jis2004_p1_dec), kt);
        if (v >= 0) { *u1 = (uint32_t)v; *n_out = 1; return 1; }
        if (find_jis213_pair_dec(kt, u1, u2)) { *n_out = 2; return 1; }
        return 0;
    }
    if (cs == ISO_JIS2000_1) {
        int64_t v = find_d32(g_jisx0213_p1_dec, ARRLEN(g_jisx0213_p1_dec), kt);
        if (v >= 0) { *u1 = (uint32_t)v; *n_out = 1; return 1; }
        if (find_jis213_pair_dec(kt, u1, u2)) { *n_out = 2; return 1; }
        return 0;
    }
    if (cs == ISO_JIS2000_2) {
        int64_t v = find_d32(g_jis2004_p2_dec, ARRLEN(g_jis2004_p2_dec), kt);
        if (v < 0) { return 0; }
        *u1 = (uint32_t)v; *n_out = 1; return 1;
    }
    if (cs == ISO_GB2312) {
        int32_t v = find_kv16(g_gb2312_dec, ARRLEN(g_gb2312_dec), kt);
        if (v < 0) { return 0; }
        *u1 = (uint32_t)v; *n_out = 1; return 1;
    }
    if (cs == ISO_KSX1001) {
        int32_t v = find_kv16(g_ksx1001_dec, ARRLEN(g_ksx1001_dec), kt);
        if (v < 0) { return 0; }
        *u1 = (uint32_t)v; *n_out = 1; return 1;
    }
    return 0;
}

/* ---- decode step ------------------------------------------------------ */

/* Return values:
 *  0: ok (check meta4[0]=in_consumed, meta4[1]=out_written)
 *  1: incomplete sequence at end when !final (in_consumed stops before it)
 * -1: error (meta4[0]=in_consumed_before_err, meta4[1]=out_written,
 *            meta4[2]=err_len, meta4[3]=reason: 0=illegal, 1=incomplete)
 */
int32_t bp_cjk_decode_step(int32_t cid, uint64_t *state, size_t scap,
    const uint8_t *in, size_t ilen, int32_t final, uint32_t *out, size_t ocap,
    uint64_t *meta4, size_t mcap) {
    (void)scap; (void)mcap;
    size_t ip = 0, op = 0;
    uint64_t st = *state;

    while (ip < ilen && op + 2 <= ocap) {
        uint8_t b0 = in[ip];

        /* ---- HZ ---- */
        if (cid == CJK_HZ) {
            int gb = (int)(st & 1u);
            if (b0 == '~') {
                if (ip + 1 >= ilen) {
                    if (!final) { goto incomplete; }
                    meta4[0] = ip; meta4[1] = op; meta4[2] = 1; meta4[3] = 1;
                    *state = st; return -1;
                }
                uint8_t b1 = in[ip + 1];
                if (!gb) {
                    if (b1 == '{') { st = 1u; ip += 2; continue; }
                    if (b1 == '~') { out[op++] = '~'; ip += 2; continue; }
                    if (b1 == '\n') { ip += 2; continue; }
                    meta4[0] = ip; meta4[1] = op; meta4[2] = 1; meta4[3] = 0;
                    *state = st; return -1;
                } else {
                    if (b1 == '}') { st = 0u; ip += 2; continue; }
                    meta4[0] = ip; meta4[1] = op; meta4[2] = 1; meta4[3] = 0;
                    *state = st; return -1;
                }
            }
            if (!gb) {
                if (b0 >= 0x80) {
                    meta4[0] = ip; meta4[1] = op; meta4[2] = 1; meta4[3] = 0;
                    *state = st; return -1;
                }
                out[op++] = b0; ip += 1; continue;
            }
            if (b0 == '\n') { st = 0u; out[op++] = '\n'; ip += 1; continue; }
            if (b0 < 0x21 || b0 > 0x77) {
                meta4[0] = ip; meta4[1] = op; meta4[2] = 1; meta4[3] = 0;
                *state = st; return -1;
            }
            if (ip + 1 >= ilen) {
                if (!final) { goto incomplete; }
                meta4[0] = ip; meta4[1] = op; meta4[2] = 1; meta4[3] = 1;
                *state = st; return -1;
            }
            uint8_t b1 = in[ip + 1];
            if (b1 < 0x21 || b1 > 0x7E) {
                meta4[0] = ip; meta4[1] = op; meta4[2] = 1; meta4[3] = 0;
                *state = st; return -1;
            }
            int32_t v = find_kv16(g_gb2312_dec, ARRLEN(g_gb2312_dec),
                (uint16_t)(((uint16_t)b0 << 8) | b1));
            if (v < 0) {
                meta4[0] = ip; meta4[1] = op; meta4[2] = 2; meta4[3] = 0;
                *state = st; return -1;
            }
            out[op++] = (uint32_t)v; ip += 2; continue;
        }

        /* ---- ISO-2022 ---- */
        if (cid >= CJK_ISO2022_KR && cid <= CJK_ISO2022_JP_EXT) {
            uint8_t g0 = (uint8_t)(st & 0xFFu);
            uint8_t g1 = (uint8_t)((st >> 8) & 0xFFu);
            uint8_t g2 = (uint8_t)((st >> 16) & 0xFFu);
            uint8_t fl = (uint8_t)((st >> 24) & 0xFFu);
            if (fl & 4u) {
                /* F_ESCTHROUGH: pass unrecognized non-ISO-2022 escape
                 * sequences through literally until an '@'..'Z' terminator. */
                out[op++] = (uint32_t)b0;
                if (b0 >= '@' && b0 <= 'Z') {
                    fl &= (uint8_t)~4u;
                    st = (uint64_t)g0 | ((uint64_t)g1 << 8)
                        | ((uint64_t)g2 << 16) | ((uint64_t)fl << 24);
                }
                ip += 1; continue;
            }
            if (b0 == 0x1B) {
                if (ip + 1 >= ilen) {
                    if (!final) { goto incomplete; }
                    meta4[0] = ip; meta4[1] = op; meta4[2] = 1; meta4[3] = 1;
                    *state = st; return -1;
                }
                uint8_t b1 = in[ip + 1];
                if (b1 == 'N' && cid == CJK_ISO2022_JP_2) {
                    fl |= 2u;
                    st = (uint64_t)g0 | ((uint64_t)g1 << 8)
                        | ((uint64_t)g2 << 16) | ((uint64_t)fl << 24);
                    ip += 2; continue;
                }
                if (b1 == '&') {
                    if (cid >= CJK_ISO2022_JP && cid <= CJK_ISO2022_JP_EXT) {
                        if (ip + 5 >= ilen) {
                            if (!final) { goto incomplete; }
                            meta4[0] = ip; meta4[1] = op;
                            meta4[2] = ilen - ip; meta4[3] = 1;
                            *state = st; return -1;
                        }
                        if (in[ip + 2] == '@' && in[ip + 3] == 0x1B
                            && in[ip + 4] == '$' && in[ip + 5] == 'B') {
                            g0 = ISO_JISX0208;
                            st = (uint64_t)g0 | ((uint64_t)g1 << 8)
                                | ((uint64_t)g2 << 16)
                                | ((uint64_t)(fl & ~2u) << 24);
                            ip += 6; continue;
                        }
                    }
                    goto iso2022_bad_esc;
                }
                if (b1 != '(' && b1 != ')' && b1 != '.' && b1 != '$') {
                    /* Unrecognized escape introducer: enter F_ESCTHROUGH. */
                    fl |= 4u;
                    st = (uint64_t)g0 | ((uint64_t)g1 << 8)
                        | ((uint64_t)g2 << 16) | ((uint64_t)fl << 24);
                    out[op++] = 0x1B;
                    ip += 1; continue;
                }
                if (ip + 2 >= ilen) {
                    if (!final) { goto incomplete; }
                    meta4[0] = ip; meta4[1] = op; meta4[2] = ilen - ip;
                    meta4[3] = 1; *state = st; return -1;
                }
                uint8_t b2 = in[ip + 2];
                if (b1 == '(') {
                    if (b2 == 'B') { g0 = ISO_ASCII; }
                    else if (b2 == 'J') { g0 = ISO_JISX0201_R; }
                    else if (b2 == 'I') { g0 = ISO_JISX0201_K; }
                    else { goto iso2022_bad_esc; }
                    st = (uint64_t)g0 | ((uint64_t)g1 << 8)
                        | ((uint64_t)g2 << 16) | ((uint64_t)(fl & ~2u) << 24);
                    ip += 3; continue;
                }
                if (b1 == '.') {
                    if (b2 == 'A') { g2 = ISO_8859_1; }
                    else if (b2 == 'F') { g2 = ISO_8859_7; }
                    else { goto iso2022_bad_esc; }
                    st = (uint64_t)g0 | ((uint64_t)g1 << 8)
                        | ((uint64_t)g2 << 16) | ((uint64_t)fl << 24);
                    ip += 3; continue;
                }
                if (b1 == '$') {
                    if (b2 == '@' || b2 == 'B') {
                        g0 = ISO_JISX0208;
                        st = (uint64_t)g0 | ((uint64_t)g1 << 8)
                            | ((uint64_t)g2 << 16) | ((uint64_t)(fl & ~2u) << 24);
                        ip += 3; continue;
                    }
                    if (b2 == 'A') {
                        g0 = ISO_GB2312;
                        st = (uint64_t)g0 | ((uint64_t)g1 << 8)
                            | ((uint64_t)g2 << 16) | ((uint64_t)(fl & ~2u) << 24);
                        ip += 3; continue;
                    }
                    if (b2 == '(' || b2 == ')') {
                        if (ip + 3 >= ilen) {
                            if (!final) { goto incomplete; }
                            meta4[0] = ip; meta4[1] = op; meta4[2] = ilen - ip;
                            meta4[3] = 1; *state = st; return -1;
                        }
                        uint8_t b3 = in[ip + 3];
                        if (b2 == ')') {
                            if (b3 == 'C') { g1 = ISO_KSX1001; }
                            else { goto iso2022_bad_esc; }
                        } else {
                            if (b3 == 'D') { g0 = ISO_JISX0212; }
                            else if (b3 == 'O') { g0 = ISO_JIS2000_1; }
                            else if (b3 == 'Q') { g0 = ISO_JIS2004_1; }
                            else if (b3 == 'P') { g0 = ISO_JIS2000_2; }
                            else if (b3 == 'C') { g0 = ISO_KSX1001; }
                            else if (b3 == 'B' || b3 == '@') { g0 = ISO_JISX0208; }
                            else { goto iso2022_bad_esc; }
                        }
                        st = (uint64_t)g0 | ((uint64_t)g1 << 8)
                            | ((uint64_t)g2 << 16) | ((uint64_t)(fl & ~2u) << 24);
                        ip += 4; continue;
                    }
                }
            iso2022_bad_esc:
                {
                    /* Match CPython _codecs_iso2022.c: scan up to 16 bytes
                     * stopping inclusively at the first '@'..'Z' final byte;
                     * if none within 16 bytes, fail on the ESC byte alone. */
                    size_t elen = 1;
                    uint64_t is_inc = 0;
                    for (size_t k = 1; k < 16; k++) {
                        if (ip + k >= ilen) {
                            if (!final) { goto incomplete; }
                            elen = ilen - ip;
                            is_inc = 1;
                            break;
                        }
                        uint8_t ec = in[ip + k];
                        if (ec >= '@' && ec <= 'Z') {
                            elen = k + 1;
                            is_inc = 0;
                            break;
                        }
                    }
                    meta4[0] = ip; meta4[1] = op; meta4[2] = elen;
                    meta4[3] = is_inc; *state = st; return -1;
                }
            }
            if (b0 == 0x0E && cid == CJK_ISO2022_KR) {
                fl |= 1u;
                st = (uint64_t)g0 | ((uint64_t)g1 << 8)
                    | ((uint64_t)g2 << 16) | ((uint64_t)fl << 24);
                ip += 1; continue;
            }
            if (b0 == 0x0F && cid == CJK_ISO2022_KR) {
                fl &= (uint8_t)~1u;
                st = (uint64_t)g0 | ((uint64_t)g1 << 8)
                    | ((uint64_t)g2 << 16) | ((uint64_t)fl << 24);
                ip += 1; continue;
            }
            if (fl & 2u) {
                fl &= (uint8_t)~2u;
                st = (uint64_t)g0 | ((uint64_t)g1 << 8)
                    | ((uint64_t)g2 << 16) | ((uint64_t)fl << 24);
                if (b0 < 0x20 || b0 > 0x7F) {
                    meta4[0] = ip; meta4[1] = op; meta4[2] = 1; meta4[3] = 0;
                    *state = st; return -1;
                }
                if (g2 == 0) {
                    /* No G2 charset designated yet: pass ASCII through. */
                    out[op++] = (uint32_t)b0;
                    ip += 1; continue;
                }
                if (g2 == ISO_8859_1) {
                    out[op++] = (uint32_t)(b0 | 0x80u);
                    ip += 1; continue;
                }
                if (g2 == ISO_8859_7) {
                    uint16_t gu = g_iso8859_7_dec[b0 - 0x20u];
                    if (gu == 0) {
                        meta4[0] = ip; meta4[1] = op; meta4[2] = 1; meta4[3] = 0;
                        *state = st; return -1;
                    }
                    out[op++] = (uint32_t)gu;
                    ip += 1; continue;
                }
                out[op++] = (uint32_t)(b0 | 0x80u);
                ip += 1; continue;
            }
            if (b0 >= 0x80) {
                meta4[0] = ip; meta4[1] = op; meta4[2] = 1; meta4[3] = 0;
                *state = st; return -1;
            }
            if (b0 == '\n' || b0 == '\r') {
                if (cid == CJK_ISO2022_KR) { fl &= (uint8_t)~1u; }
                g0 = ISO_ASCII;
                st = (uint64_t)g0 | ((uint64_t)g1 << 8)
                    | ((uint64_t)g2 << 16) | ((uint64_t)fl << 24);
                out[op++] = b0; ip += 1; continue;
            }
            uint8_t active = (fl & 1u) ? g1 : g0;
            if (b0 < 0x21 || b0 > 0x7E || active == ISO_ASCII) {
                out[op++] = b0; ip += 1; continue;
            }
            if (active == ISO_JISX0201_R) {
                if (b0 == 0x5C) { out[op++] = 0x00A5u; }
                else if (b0 == 0x7E) { out[op++] = 0x203Eu; }
                else { out[op++] = b0; }
                ip += 1; continue;
            }
            if (active == ISO_JISX0201_K) {
                if (b0 >= 0x21 && b0 <= 0x5F) {
                    out[op++] = 0xFF61u + (uint32_t)(b0 - 0x21);
                    ip += 1; continue;
                }
                meta4[0] = ip; meta4[1] = op; meta4[2] = 1; meta4[3] = 0;
                *state = st; return -1;
            }
            if (iso_is_2byte(active)) {
                if (ip + 1 >= ilen) {
                    if (!final) { goto incomplete; }
                    meta4[0] = ip; meta4[1] = op; meta4[2] = 1; meta4[3] = 1;
                    *state = st; return -1;
                }
                uint8_t b1 = in[ip + 1];
                if (b1 < 0x21 || b1 > 0x7E) {
                    meta4[0] = ip; meta4[1] = op; meta4[2] = 1; meta4[3] = 0;
                    *state = st; return -1;
                }
                uint32_t u1 = 0, u2 = 0; int n_out = 0;
                if (!iso_decode_2byte(active, (uint16_t)(((uint16_t)b0 << 8) | b1),
                    &u1, &u2, &n_out)) {
                    meta4[0] = ip; meta4[1] = op; meta4[2] = 2; meta4[3] = 0;
                    *state = st; return -1;
                }
                out[op++] = u1;
                if (n_out == 2) { out[op++] = u2; }
                ip += 2; continue;
            }
            meta4[0] = ip; meta4[1] = op; meta4[2] = 1; meta4[3] = 0;
            *state = st; return -1;
        }

        /* ---- ASCII fast path for all non-stateful codecs ---- */
        if (b0 < 0x80) {
            if ((cid == CJK_SHIFT_JIS_2004 || cid == CJK_SHIFT_JISX0213)
                && (b0 == 0x5C || b0 == 0x7E)) {
                out[op++] = (b0 == 0x5C) ? 0x00A5u : 0x203Eu;
            } else {
                out[op++] = b0;
            }
            ip += 1;
            continue;
        }

        /* ---- GB2312 ---- */
        if (cid == CJK_GB2312) {
            if (b0 < 0xA1 || b0 > 0xFE) {
                meta4[0] = ip; meta4[1] = op; meta4[2] = 1; meta4[3] = 0;
                return -1;
            }
            if (ip + 1 >= ilen) {
                if (!final) { goto incomplete; }
                meta4[0] = ip; meta4[1] = op; meta4[2] = 1; meta4[3] = 1;
                return -1;
            }
            uint8_t b1 = in[ip + 1];
            if (b1 < 0xA1 || b1 > 0xFE) {
                meta4[0] = ip; meta4[1] = op; meta4[2] = 1; meta4[3] = 0;
                return -1;
            }
            int32_t v = find_kv16(g_gb2312_dec, ARRLEN(g_gb2312_dec),
                (uint16_t)((((uint16_t)(b0 & 0x7F)) << 8) | (b1 & 0x7F)));
            if (v < 0) {
                meta4[0] = ip; meta4[1] = op; meta4[2] = 1; meta4[3] = 0;
                return -1;
            }
            out[op++] = (uint32_t)v; ip += 2; continue;
        }

        /* ---- GBK / GB18030 ---- */
        if (cid == CJK_GBK || cid == CJK_GB18030) {
            if (b0 == 0x80 && cid == CJK_GBK) {
                meta4[0] = ip; meta4[1] = op; meta4[2] = 1; meta4[3] = 0;
                return -1;
            }
            if (b0 < 0x81 || b0 > 0xFE) {
                meta4[0] = ip; meta4[1] = op; meta4[2] = 1; meta4[3] = 0;
                return -1;
            }
            if (ip + 1 >= ilen) {
                if (!final) { goto incomplete; }
                meta4[0] = ip; meta4[1] = op; meta4[2] = 1; meta4[3] = 1;
                return -1;
            }
            uint8_t b1 = in[ip + 1];
            if (cid == CJK_GB18030 && b1 >= 0x30 && b1 <= 0x39) {
                if (ip + 3 >= ilen) {
                    if (!final) { goto incomplete; }
                    meta4[0] = ip; meta4[1] = op; meta4[2] = ilen - ip;
                    meta4[3] = 1; return -1;
                }
                uint8_t b2 = in[ip + 2], b3 = in[ip + 3];
                if (b2 < 0x81 || b2 > 0xFE || b3 < 0x30 || b3 > 0x39) {
                    meta4[0] = ip; meta4[1] = op; meta4[2] = 1; meta4[3] = 0;
                    return -1;
                }
                int64_t u = gb18030_dec4(b0, b1, b2, b3);
                if (u < 0) {
                    meta4[0] = ip; meta4[1] = op; meta4[2] = 1; meta4[3] = 0;
                    return -1;
                }
                out[op++] = (uint32_t)u; ip += 4; continue;
            }
            if (!((b1 >= 0x40 && b1 <= 0x7E) || (b1 >= 0x80 && b1 <= 0xFE))) {
                meta4[0] = ip; meta4[1] = op; meta4[2] = 1; meta4[3] = 0;
                return -1;
            }
            uint16_t key2 = (uint16_t)(((uint16_t)b0 << 8) | b1);
            int32_t v = -1;
            if (cid == CJK_GB18030) {
                v = find_kv16(g_gb18030_2b_dec, ARRLEN(g_gb18030_2b_dec), key2);
            }
            if (v < 0) {
                v = find_kv16(g_gbk_dec, ARRLEN(g_gbk_dec), key2);
            }
            if (v < 0) {
                meta4[0] = ip; meta4[1] = op; meta4[2] = 1; meta4[3] = 0;
                return -1;
            }
            out[op++] = (uint32_t)v; ip += 2; continue;
        }

        /* ---- Shift-JIS family ---- */
        if (cid == CJK_CP932 || cid == CJK_SHIFT_JIS
            || cid == CJK_SHIFT_JIS_2004 || cid == CJK_SHIFT_JISX0213) {
            if (b0 >= 0xA1 && b0 <= 0xDF) {
                out[op++] = 0xFF61u + (uint32_t)(b0 - 0xA1);
                ip += 1; continue;
            }
            int lead_ok = (b0 >= 0x81 && b0 <= 0x9F)
                || (b0 >= 0xE0 && b0 <= 0xEF)
                || (cid != CJK_SHIFT_JIS && b0 >= 0xF0 && b0 <= 0xFC);
            if (!lead_ok) {
                meta4[0] = ip; meta4[1] = op; meta4[2] = 1; meta4[3] = 0;
                return -1;
            }
            if (ip + 1 >= ilen) {
                if (!final) { goto incomplete; }
                meta4[0] = ip; meta4[1] = op; meta4[2] = 1; meta4[3] = 1;
                return -1;
            }
            uint8_t b1 = in[ip + 1];
            if (!((b1 >= 0x40 && b1 <= 0x7E) || (b1 >= 0x80 && b1 <= 0xFC))) {
                meta4[0] = ip; meta4[1] = op; meta4[2] = 1; meta4[3] = 0;
                return -1;
            }
            if (cid == CJK_CP932) {
                int32_t v = find_kv16(g_cp932_dec, ARRLEN(g_cp932_dec),
                    (uint16_t)(((uint16_t)b0 << 8) | b1));
                if (v < 0) {
                    meta4[0] = ip; meta4[1] = op; meta4[2] = 1; meta4[3] = 0;
                    return -1;
                }
                out[op++] = (uint32_t)v; ip += 2; continue;
            }
            uint16_t kt = 0; int plane = 0;
            if (!sjis_to_jis(b0, b1, cid != CJK_SHIFT_JIS, &kt, &plane)) {
                meta4[0] = ip; meta4[1] = op; meta4[2] = 1; meta4[3] = 0;
                return -1;
            }
            if (cid == CJK_SHIFT_JIS) {
                int32_t v = find_kv16(g_jis0208_dec, ARRLEN(g_jis0208_dec), kt);
                if (v < 0) {
                    meta4[0] = ip; meta4[1] = op; meta4[2] = 1; meta4[3] = 0;
                    return -1;
                }
                out[op++] = (uint32_t)v; ip += 2; continue;
            }
            if (plane == 1) {
                if (kt == 0x2140u) {
                    /* Shift-JIS-2004 / Shift-JISX0213 maps 0x815F to U+005C. */
                    out[op++] = 0x005Cu; ip += 2; continue;
                }
                int64_t v = (cid == CJK_SHIFT_JIS_2004)
                    ? find_d32(g_jis2004_p1_dec, ARRLEN(g_jis2004_p1_dec), kt)
                    : find_d32(g_jisx0213_p1_dec, ARRLEN(g_jisx0213_p1_dec), kt);
                if (v >= 0) { out[op++] = (uint32_t)v; ip += 2; continue; }
                uint32_t u1 = 0, u2 = 0;
                if (find_jis213_pair_dec(kt, &u1, &u2)) {
                    out[op++] = u1; out[op++] = u2; ip += 2; continue;
                }
            } else {
                int64_t v = (cid == CJK_SHIFT_JIS_2004)
                    ? find_d32(g_jis2004_p2_dec, ARRLEN(g_jis2004_p2_dec), kt)
                    : find_d32(g_jisx0213_p2_dec, ARRLEN(g_jisx0213_p2_dec), kt);
                if (v >= 0) { out[op++] = (uint32_t)v; ip += 2; continue; }
            }
            meta4[0] = ip; meta4[1] = op; meta4[2] = 1; meta4[3] = 0;
            return -1;
        }

        /* ---- EUC-JP family ---- */
        if (cid == CJK_EUC_JP || cid == CJK_EUC_JIS_2004
            || cid == CJK_EUC_JISX0213) {
            if (b0 == 0x8E) {
                if (ip + 1 >= ilen) {
                    if (!final) { goto incomplete; }
                    meta4[0] = ip; meta4[1] = op; meta4[2] = 1; meta4[3] = 1;
                    return -1;
                }
                uint8_t b1 = in[ip + 1];
                if (b1 < 0xA1 || b1 > 0xDF) {
                    meta4[0] = ip; meta4[1] = op; meta4[2] = 1; meta4[3] = 0;
                    return -1;
                }
                out[op++] = 0xFF61u + (uint32_t)(b1 - 0xA1);
                ip += 2; continue;
            }
            if (b0 == 0x8F) {
                if (ip + 2 >= ilen) {
                    if (!final) { goto incomplete; }
                    meta4[0] = ip; meta4[1] = op; meta4[2] = ilen - ip;
                    meta4[3] = 1; return -1;
                }
                uint8_t b1 = in[ip + 1], b2 = in[ip + 2];
                if (b1 < 0xA1 || b1 > 0xFE || b2 < 0xA1 || b2 > 0xFE) {
                    meta4[0] = ip; meta4[1] = op; meta4[2] = 1; meta4[3] = 0;
                    return -1;
                }
                uint16_t kt = (uint16_t)((((uint16_t)(b1 & 0x7F)) << 8)
                    | (b2 & 0x7F));
                int64_t v = (cid == CJK_EUC_JP)
                    ? (int64_t)find_kv16(g_jis0212_dec, ARRLEN(g_jis0212_dec), kt)
                    : (cid == CJK_EUC_JIS_2004)
                        ? find_d32(g_jis2004_p2_dec, ARRLEN(g_jis2004_p2_dec), kt)
                        : find_d32(g_jisx0213_p2_dec, ARRLEN(g_jisx0213_p2_dec), kt);
                if (v < 0) {
                    meta4[0] = ip; meta4[1] = op; meta4[2] = 3; meta4[3] = 0;
                    return -1;
                }
                out[op++] = (uint32_t)v; ip += 3; continue;
            }
            if (b0 < 0xA1 || b0 > 0xFE) {
                meta4[0] = ip; meta4[1] = op; meta4[2] = 1; meta4[3] = 0;
                return -1;
            }
            if (ip + 1 >= ilen) {
                if (!final) { goto incomplete; }
                meta4[0] = ip; meta4[1] = op; meta4[2] = 1; meta4[3] = 1;
                return -1;
            }
            uint8_t b1 = in[ip + 1];
            if (b1 < 0xA1 || b1 > 0xFE) {
                meta4[0] = ip; meta4[1] = op; meta4[2] = 1; meta4[3] = 0;
                return -1;
            }
            uint16_t kt = (uint16_t)((((uint16_t)(b0 & 0x7F)) << 8)
                | (b1 & 0x7F));
            if (cid == CJK_EUC_JP) {
                int32_t v = find_kv16(g_jis0208_dec, ARRLEN(g_jis0208_dec), kt);
                if (v < 0) {
                    meta4[0] = ip; meta4[1] = op; meta4[2] = 2; meta4[3] = 0;
                    return -1;
                }
                out[op++] = (uint32_t)v; ip += 2; continue;
            }
            int64_t v = (cid == CJK_EUC_JIS_2004)
                ? find_d32(g_jis2004_p1_dec, ARRLEN(g_jis2004_p1_dec), kt)
                : find_d32(g_jisx0213_p1_dec, ARRLEN(g_jisx0213_p1_dec), kt);
            if (v >= 0) { out[op++] = (uint32_t)v; ip += 2; continue; }
            uint32_t u1 = 0, u2 = 0;
            if (find_jis213_pair_dec(kt, &u1, &u2)) {
                out[op++] = u1; out[op++] = u2; ip += 2; continue;
            }
            meta4[0] = ip; meta4[1] = op; meta4[2] = 2; meta4[3] = 0;
            return -1;
        }

        /* ---- EUC-KR / CP949 / Johab / Big5 / CP950 / Big5-HKSCS ---- */
        {
            int lead_ok = 0;
            if (cid == CJK_EUC_KR) { lead_ok = (b0 >= 0xA1 && b0 <= 0xFE); }
            else if (cid == CJK_CP949) { lead_ok = (b0 >= 0x81 && b0 <= 0xFE); }
            else if (cid == CJK_JOHAB) { lead_ok = (b0 >= 0x84 && b0 <= 0xF9); }
            else if (cid == CJK_BIG5) { lead_ok = (b0 >= 0xA1 && b0 <= 0xF9); }
            else { lead_ok = (b0 >= 0x81 && b0 <= 0xFE); }
            if (!lead_ok) {
                meta4[0] = ip; meta4[1] = op; meta4[2] = 1; meta4[3] = 0;
                return -1;
            }
            if (ip + 1 >= ilen) {
                if (!final) { goto incomplete; }
                meta4[0] = ip; meta4[1] = op; meta4[2] = 1; meta4[3] = 1;
                return -1;
            }
            uint8_t b1 = in[ip + 1];
            uint16_t key = (uint16_t)(((uint16_t)b0 << 8) | b1);
            int64_t v = -1;
            if (cid == CJK_EUC_KR) {
                if (b1 < 0xA1 || b1 > 0xFE) {
                    meta4[0] = ip; meta4[1] = op; meta4[2] = 1; meta4[3] = 0;
                    return -1;
                }
                /* KS X 1001 8-byte composed Hangul filler sequence (0xA4 0xD4). */
                if (b0 == 0xA4 && b1 == 0xD4) {
                    if (ip + 8 > ilen) {
                        if (!final) { goto incomplete; }
                        meta4[0] = ip; meta4[1] = op; meta4[2] = ilen - ip;
                        meta4[3] = 1; return -1;
                    }
                    int li = (in[ip + 2] == 0xA4) ? euckr_lead_idx(in[ip + 3]) : -1;
                    int vi = (in[ip + 4] == 0xA4 && in[ip + 5] >= 0xBF && in[ip + 5] <= 0xD3)
                        ? (int)(in[ip + 5] - 0xBF) : -1;
                    int ti = (in[ip + 6] == 0xA4) ? euckr_tail_idx(in[ip + 7]) : -1;
                    if (li >= 0 && vi >= 0 && ti >= 0) {
                        out[op++] = 0xAC00u + (uint32_t)((li * 21 + vi) * 28 + ti);
                        ip += 8; continue;
                    }
                    meta4[0] = ip; meta4[1] = op; meta4[2] = 1; meta4[3] = 0;
                    return -1;
                }
                v = find_kv16(g_ksx1001_dec, ARRLEN(g_ksx1001_dec),
                    (uint16_t)((((uint16_t)(b0 & 0x7F)) << 8) | (b1 & 0x7F)));
            } else if (cid == CJK_CP949) {
                v = find_kv16(g_cp949_dec, ARRLEN(g_cp949_dec), key);
            } else if (cid == CJK_JOHAB) {
                v = find_kv16(g_johab_dec, ARRLEN(g_johab_dec), key);
                if (v < 0) {
                    meta4[0] = ip; meta4[1] = op; meta4[2] = 1; meta4[3] = 0;
                    return -1;
                }
            } else if (cid == CJK_BIG5) {
                v = find_kv16(g_big5_dec, ARRLEN(g_big5_dec), key);
            } else if (cid == CJK_CP950) {
                v = find_kv16(g_cp950_dec, ARRLEN(g_cp950_dec), key);
            } else if (cid == CJK_BIG5HKSCS) {
                uint32_t u1 = 0, u2 = 0;
                if (find_hkscs_pair_dec(key, &u1, &u2)) {
                    out[op++] = u1; out[op++] = u2; ip += 2; continue;
                }
                v = find_d32(g_hkscs_dec, ARRLEN(g_hkscs_dec), key);
            }
            if (v < 0) {
                meta4[0] = ip; meta4[1] = op; meta4[2] = 1; meta4[3] = 0;
                return -1;
            }
            out[op++] = (uint32_t)v; ip += 2; continue;
        }
    }

    meta4[0] = ip; meta4[1] = op; meta4[2] = 0; meta4[3] = 0;
    *state = st;
    return 0;

incomplete:
    meta4[0] = ip; meta4[1] = op; meta4[2] = 0; meta4[3] = 1;
    *state = st;
    return 1;
}

/* ---- encode helpers --------------------------------------------------- */

static int encode_jis213_single(int32_t cid, uint32_t u, uint64_t *st,
    uint8_t *out, size_t *op, size_t ocap) {
    int is_2004 = (cid == CJK_EUC_JIS_2004 || cid == CJK_SHIFT_JIS_2004
        || cid == CJK_ISO2022_JP_2004);
    int is_sjis = (cid == CJK_SHIFT_JIS_2004 || cid == CJK_SHIFT_JISX0213);
    int is_iso = (cid == CJK_ISO2022_JP_2004 || cid == CJK_ISO2022_JP_3);

    if (u < 0x80) {
        if (is_sjis && u == 0x5C) {
            if (*op + 2 > ocap) { return -2; }
            out[(*op)++] = 0x81u; out[(*op)++] = 0x5Fu;
            return 1;
        }
        if (is_sjis && u == 0x7E) { return 0; }
        if (is_iso) {
            uint8_t g0 = (uint8_t)(*st & 0xFFu);
            if (g0 != ISO_ASCII) {
                if (*op + 4 > ocap) { return -2; }
                out[(*op)++] = 0x1B; out[(*op)++] = '('; out[(*op)++] = 'B';
                *st = (*st & ~0xFFull) | ISO_ASCII;
            }
        }
        if (*op + 1 > ocap) { return -2; }
        out[(*op)++] = (uint8_t)u;
        return 1;
    }
    if (is_sjis && u == 0xFF3Cu) { return 0; }
    if (is_sjis && (u == 0x00A5u || u == 0x203Eu)) {
        if (*op + 1 > ocap) { return -2; }
        out[(*op)++] = (u == 0x00A5u) ? 0x5Cu : 0x7Eu;
        return 1;
    }
    if (!is_iso && u >= 0xFF61u && u <= 0xFF9Fu) {
        if (is_sjis) {
            if (*op + 1 > ocap) { return -2; }
            out[(*op)++] = (uint8_t)(0xA1u + (u - 0xFF61u));
        } else {
            if (*op + 2 > ocap) { return -2; }
            out[(*op)++] = 0x8E;
            out[(*op)++] = (uint8_t)(0xA1u + (u - 0xFF61u));
        }
        return 1;
    }
    int32_t kt = is_2004
        ? find_e32(g_jis2004_p1_enc, ARRLEN(g_jis2004_p1_enc), u)
        : find_e32(g_jisx0213_p1_enc, ARRLEN(g_jisx0213_p1_enc), u);
    int plane = 1;
    if (kt < 0) {
        kt = is_2004
            ? find_e32(g_jis2004_p2_enc, ARRLEN(g_jis2004_p2_enc), u)
            : find_e32(g_jisx0213_p2_enc, ARRLEN(g_jisx0213_p2_enc), u);
        plane = 2;
    }
    if (kt < 0) { return 0; }
    if (is_sjis) {
        uint8_t s1 = 0, s2 = 0;
        if (!jis_to_sjis((uint16_t)kt, plane, &s1, &s2)) { return 0; }
        if (*op + 2 > ocap) { return -2; }
        out[(*op)++] = s1; out[(*op)++] = s2;
        return 1;
    }
    if (is_iso) {
        uint8_t want_cs = (plane == 2) ? ISO_JIS2000_2
            : (find_kv16(g_jis0208_dec, ARRLEN(g_jis0208_dec), (uint16_t)kt) >= 0)
                ? ISO_JISX0208
                : (is_2004 ? ISO_JIS2004_1 : ISO_JIS2000_1);
        uint8_t g0 = (uint8_t)(*st & 0xFFu);
        if (g0 != want_cs) {
            if (*op + 6 > ocap) { return -2; }
            if (want_cs == ISO_JISX0208) {
                out[(*op)++] = 0x1B; out[(*op)++] = '$'; out[(*op)++] = 'B';
            } else {
                out[(*op)++] = 0x1B; out[(*op)++] = '$'; out[(*op)++] = '(';
                out[(*op)++] = (want_cs == ISO_JIS2000_2) ? 'P'
                    : (want_cs == ISO_JIS2004_1 ? 'Q' : 'O');
            }
            *st = (*st & ~0xFFull) | want_cs;
        }
        if (*op + 2 > ocap) { return -2; }
        out[(*op)++] = (uint8_t)(kt >> 8);
        out[(*op)++] = (uint8_t)(kt & 0xFF);
        return 1;
    }
    if (plane == 1) {
        if (*op + 2 > ocap) { return -2; }
        out[(*op)++] = (uint8_t)((kt >> 8) | 0x80u);
        out[(*op)++] = (uint8_t)((kt & 0xFFu) | 0x80u);
    } else {
        if (*op + 3 > ocap) { return -2; }
        out[(*op)++] = 0x8F;
        out[(*op)++] = (uint8_t)((kt >> 8) | 0x80u);
        out[(*op)++] = (uint8_t)((kt & 0xFFu) | 0x80u);
    }
    return 1;
}

static int encode_jis213_kt1(int32_t cid, uint16_t kt, uint64_t *st,
    uint8_t *out, size_t *op, size_t ocap) {
    int is_sjis = (cid == CJK_SHIFT_JIS_2004 || cid == CJK_SHIFT_JISX0213);
    int is_iso = (cid == CJK_ISO2022_JP_2004 || cid == CJK_ISO2022_JP_3);
    if (is_sjis) {
        uint8_t s1 = 0, s2 = 0;
        if (!jis_to_sjis(kt, 1, &s1, &s2)) { return 0; }
        if (*op + 2 > ocap) { return -2; }
        out[(*op)++] = s1; out[(*op)++] = s2;
        return 1;
    }
    if (is_iso) {
        uint8_t want_cs = (cid == CJK_ISO2022_JP_2004)
            ? ISO_JIS2004_1 : ISO_JIS2000_1;
        uint8_t g0 = (uint8_t)(*st & 0xFFu);
        if (g0 != want_cs) {
            if (*op + 6 > ocap) { return -2; }
            out[(*op)++] = 0x1B; out[(*op)++] = '$'; out[(*op)++] = '(';
            out[(*op)++] = (want_cs == ISO_JIS2004_1) ? 'Q' : 'O';
            *st = (*st & ~0xFFull) | want_cs;
        }
        if (*op + 2 > ocap) { return -2; }
        out[(*op)++] = (uint8_t)(kt >> 8);
        out[(*op)++] = (uint8_t)(kt & 0xFF);
        return 1;
    }
    if (*op + 2 > ocap) { return -2; }
    out[(*op)++] = (uint8_t)((kt >> 8) | 0x80u);
    out[(*op)++] = (uint8_t)((kt & 0xFFu) | 0x80u);
    return 1;
}

int32_t bp_cjk_encode_step(int32_t cid, uint64_t *state, size_t scap,
    const uint32_t *in, size_t ilen, int32_t final, uint8_t *out, size_t ocap,
    uint64_t *meta4, size_t mcap) {
    (void)scap; (void)mcap;
    size_t ip = 0, op = 0;
    uint64_t st = *state;

    int is_213 = (cid == CJK_EUC_JIS_2004 || cid == CJK_EUC_JISX0213
        || cid == CJK_SHIFT_JIS_2004 || cid == CJK_SHIFT_JISX0213
        || cid == CJK_ISO2022_JP_2004 || cid == CJK_ISO2022_JP_3);

    /* Flush pending JIS 0213 base character if any. */
    if (is_213 && (st >> 32) != 0) {
        uint32_t pending = (uint32_t)(st >> 32);
        if (ip < ilen) {
            int32_t pkt = find_jis213_pair_enc(pending, in[ip]);
            if (pkt >= 0) {
                st &= 0xFFFFFFFFull;
                int r = encode_jis213_kt1(cid, (uint16_t)pkt, &st, out, &op, ocap);
                if (r == -2) { st |= ((uint64_t)pending << 32); goto done; }
                ip += 1;
            } else {
                st &= 0xFFFFFFFFull;
                int r = encode_jis213_single(cid, pending, &st, out, &op, ocap);
                if (r == -2) { st |= ((uint64_t)pending << 32); goto done; }
                if (r == 0) {
                    meta4[0] = ip; meta4[1] = op; meta4[2] = 1; meta4[3] = 0;
                    *state = st; return -1;
                }
            }
        } else if (final) {
            st &= 0xFFFFFFFFull;
            int r = encode_jis213_single(cid, pending, &st, out, &op, ocap);
            if (r == -2) { st |= ((uint64_t)pending << 32); goto done; }
        }
    }

    /* Flush pending Big5-HKSCS base character (Ê / ê) if any. */
    if (cid == CJK_BIG5HKSCS && (st >> 32) != 0) {
        uint32_t pending = (uint32_t)(st >> 32);
        if (ip < ilen) {
            int32_t pk = find_hkscs_pair_enc(pending, in[ip]);
            if (pk >= 0) {
                if (op + 2 > ocap) { goto done; }
                st &= 0xFFFFFFFFull;
                out[op++] = (uint8_t)(pk >> 8);
                out[op++] = (uint8_t)(pk & 0xFF);
                ip += 1;
            } else {
                if (op + 2 > ocap) { goto done; }
                st &= 0xFFFFFFFFull;
                if (pending < 0x80u) {
                    out[op++] = (uint8_t)pending;
                } else {
                    int32_t sv = find_e32(g_hkscs_enc, ARRLEN(g_hkscs_enc), pending);
                    if (sv < 0) { goto enc_err; }
                    out[op++] = (uint8_t)(sv >> 8);
                    out[op++] = (uint8_t)(sv & 0xFF);
                }
            }
        } else if (final) {
            if (op + 2 > ocap) { goto done; }
            st &= 0xFFFFFFFFull;
            if (pending < 0x80u) {
                out[op++] = (uint8_t)pending;
            } else {
                int32_t sv = find_e32(g_hkscs_enc, ARRLEN(g_hkscs_enc), pending);
                if (sv < 0) { goto enc_err; }
                out[op++] = (uint8_t)(sv >> 8);
                out[op++] = (uint8_t)(sv & 0xFF);
            }
        }
    }

    while (ip < ilen && op + 12 <= ocap) {
        uint32_t u = in[ip];

        /* ---- HZ ---- */
        if (cid == CJK_HZ) {
            int gb = (int)(st & 1u);
            if (u < 0x80) {
                if (gb) { out[op++] = '~'; out[op++] = '}'; st = 0u; }
                if (u == '~') { out[op++] = '~'; out[op++] = '~'; }
                else { out[op++] = (uint8_t)u; }
                ip += 1; continue;
            }
            if (u >= 0x10000u) { goto enc_err; }
            int32_t kt = find_kv16(g_gb2312_enc, ARRLEN(g_gb2312_enc),
                (uint16_t)u);
            if (kt < 0) { goto enc_err; }
            if (!gb) { out[op++] = '~'; out[op++] = '{'; st = 1u; }
            out[op++] = (uint8_t)(kt >> 8);
            out[op++] = (uint8_t)(kt & 0xFF);
            ip += 1; continue;
        }

        /* ---- ISO-2022-KR ---- */
        if (cid == CJK_ISO2022_KR) {
            uint8_t g1 = (uint8_t)((st >> 8) & 0xFFu);
            uint8_t fl = (uint8_t)((st >> 24) & 0xFFu);
            if (u < 0x80) {
                if (fl & 1u) {
                    out[op++] = 0x0F;
                    fl &= (uint8_t)~1u;
                    st = ((uint64_t)g1 << 8) | ((uint64_t)fl << 24);
                }
                out[op++] = (uint8_t)u; ip += 1; continue;
            }
            if (u >= 0x10000u) { goto enc_err; }
            int32_t kt = find_kv16(g_ksx1001_enc, ARRLEN(g_ksx1001_enc),
                (uint16_t)u);
            if (kt < 0) { goto enc_err; }
            if (g1 != ISO_KSX1001) {
                out[op++] = 0x1B; out[op++] = '$';
                out[op++] = ')'; out[op++] = 'C';
                g1 = ISO_KSX1001;
            }
            if (!(fl & 1u)) {
                out[op++] = 0x0E;
                fl |= 1u;
            }
            st = ((uint64_t)g1 << 8) | ((uint64_t)fl << 24);
            out[op++] = (uint8_t)(kt >> 8);
            out[op++] = (uint8_t)(kt & 0xFF);
            ip += 1; continue;
        }

        /* ---- JIS 0213 family (euc_jis_2004, shift_jis_2004, iso2022_jp_2004/3) ---- */
        if (is_213) {
            if (is_jis213_pair_first(u)) {
                if (ip + 1 < ilen) {
                    int32_t pkt = find_jis213_pair_enc(u, in[ip + 1]);
                    if (pkt >= 0) {
                        int r = encode_jis213_kt1(cid, (uint16_t)pkt, &st,
                            out, &op, ocap);
                        if (r == -2) { goto done; }
                        ip += 2; continue;
                    }
                } else if (!final) {
                    st = (st & 0xFFFFFFFFull) | ((uint64_t)u << 32);
                    ip += 1; continue;
                }
            }
            int r = encode_jis213_single(cid, u, &st, out, &op, ocap);
            if (r == -2) { goto done; }
            if (r == 0) { goto enc_err; }
            ip += 1; continue;
        }

        /* ---- ISO-2022-JP / JP_1 / JP_2 / JP_EXT ---- */
        if (cid == CJK_ISO2022_JP || cid == CJK_ISO2022_JP_1
            || cid == CJK_ISO2022_JP_2 || cid == CJK_ISO2022_JP_EXT) {
            uint8_t g0 = (uint8_t)(st & 0xFFu);
            if (u < 0x80) {
                if (g0 != ISO_ASCII) {
                    out[op++] = 0x1B; out[op++] = '('; out[op++] = 'B';
                    g0 = ISO_ASCII;
                    st = (st & ~0xFFull) | g0;
                }
                out[op++] = (uint8_t)u; ip += 1; continue;
            }
            if (u >= 0x10000u) { goto enc_err; }
            if (cid == CJK_ISO2022_JP_EXT && u >= 0xFF61u && u <= 0xFF9Fu) {
                if (g0 != ISO_JISX0201_K) {
                    out[op++] = 0x1B; out[op++] = '('; out[op++] = 'I';
                    st = (st & ~0xFFull) | ISO_JISX0201_K;
                }
                out[op++] = (uint8_t)(0x21u + (u - 0xFF61u));
                ip += 1; continue;
            }
            int32_t kt = find_kv16(g_jis0208_enc, ARRLEN(g_jis0208_enc),
                (uint16_t)u);
            uint8_t want_cs = ISO_JISX0208;
            if (kt < 0 && cid != CJK_ISO2022_JP) {
                kt = find_kv16(g_jis0212_enc, ARRLEN(g_jis0212_enc),
                    (uint16_t)u);
                want_cs = ISO_JISX0212;
            }
            if (kt < 0 && cid == CJK_ISO2022_JP_2) {
                kt = find_kv16(g_gb2312_enc, ARRLEN(g_gb2312_enc), (uint16_t)u);
                if (kt >= 0) { want_cs = ISO_GB2312; }
                else {
                    kt = find_kv16(g_ksx1001_enc, ARRLEN(g_ksx1001_enc),
                        (uint16_t)u);
                    if (kt >= 0) { want_cs = ISO_KSX1001; }
                }
            }
            if (kt < 0) { goto enc_err; }
            if (g0 != want_cs) {
                if (want_cs == ISO_JISX0208) {
                    out[op++] = 0x1B; out[op++] = '$'; out[op++] = 'B';
                } else if (want_cs == ISO_JISX0212) {
                    out[op++] = 0x1B; out[op++] = '$'; out[op++] = '(';
                    out[op++] = 'D';
                } else if (want_cs == ISO_GB2312) {
                    out[op++] = 0x1B; out[op++] = '$'; out[op++] = 'A';
                } else {
                    out[op++] = 0x1B; out[op++] = '$'; out[op++] = '(';
                    out[op++] = 'C';
                }
                st = (st & ~0xFFull) | want_cs;
            }
            out[op++] = (uint8_t)(kt >> 8);
            out[op++] = (uint8_t)(kt & 0xFF);
            ip += 1; continue;
        }

        /* ---- ASCII fast path for stateless codecs ---- */
        if (u < 0x80) {
            out[op++] = (uint8_t)u; ip += 1; continue;
        }

        /* ---- GB2312 ---- */
        if (cid == CJK_GB2312) {
            if (u >= 0x10000u) { goto enc_err; }
            int32_t kt = find_kv16(g_gb2312_enc, ARRLEN(g_gb2312_enc),
                (uint16_t)u);
            if (kt < 0) { goto enc_err; }
            out[op++] = (uint8_t)((kt >> 8) | 0x80u);
            out[op++] = (uint8_t)((kt & 0xFFu) | 0x80u);
            ip += 1; continue;
        }

        /* ---- GBK / GB18030 ---- */
        if (cid == CJK_GBK || cid == CJK_GB18030) {
            if (u < 0x10000u) {
                int32_t v = -1;
                if (cid == CJK_GB18030) {
                    v = find_kv16(g_gb18030_2b_enc, ARRLEN(g_gb18030_2b_enc),
                        (uint16_t)u);
                }
                if (v < 0) {
                    v = find_kv16(g_gbk_enc, ARRLEN(g_gbk_enc), (uint16_t)u);
                }
                if (v >= 0) {
                    out[op++] = (uint8_t)(v >> 8);
                    out[op++] = (uint8_t)(v & 0xFF);
                    ip += 1; continue;
                }
            }
            if (cid == CJK_GB18030) {
                uint8_t b4[4];
                if (gb18030_enc4(u, b4)) {
                    out[op++] = b4[0]; out[op++] = b4[1];
                    out[op++] = b4[2]; out[op++] = b4[3];
                    ip += 1; continue;
                }
            }
            goto enc_err;
        }

        /* ---- CP932 / Shift-JIS ---- */
        if (cid == CJK_CP932 || cid == CJK_SHIFT_JIS) {
            if (u >= 0xFF61u && u <= 0xFF9Fu) {
                out[op++] = (uint8_t)(0xA1u + (u - 0xFF61u));
                ip += 1; continue;
            }
            if (cid == CJK_SHIFT_JIS) {
                if (u == 0x00A5u) { out[op++] = 0x5C; ip += 1; continue; }
                if (u == 0x203Eu) { out[op++] = 0x7E; ip += 1; continue; }
            }
            if (u >= 0x10000u) { goto enc_err; }
            if (cid == CJK_CP932) {
                int32_t v = find_kv16(g_cp932_enc, ARRLEN(g_cp932_enc),
                    (uint16_t)u);
                if (v < 0) { goto enc_err; }
                out[op++] = (uint8_t)(v >> 8);
                out[op++] = (uint8_t)(v & 0xFF);
                ip += 1; continue;
            }
            int32_t kt = find_kv16(g_jis0208_enc, ARRLEN(g_jis0208_enc),
                (uint16_t)u);
            if (kt < 0) { goto enc_err; }
            uint8_t s1 = 0, s2 = 0;
            jis_to_sjis((uint16_t)kt, 1, &s1, &s2);
            out[op++] = s1; out[op++] = s2; ip += 1; continue;
        }

        /* ---- EUC-JP ---- */
        if (cid == CJK_EUC_JP) {
            if (u == 0x00A5u) { out[op++] = 0x5C; ip += 1; continue; }
            if (u == 0x203Eu) { out[op++] = 0x7E; ip += 1; continue; }
            if (u >= 0xFF61u && u <= 0xFF9Fu) {
                out[op++] = 0x8E;
                out[op++] = (uint8_t)(0xA1u + (u - 0xFF61u));
                ip += 1; continue;
            }
            if (u >= 0x10000u) { goto enc_err; }
            int32_t kt = find_kv16(g_jis0208_enc, ARRLEN(g_jis0208_enc),
                (uint16_t)u);
            if (kt >= 0) {
                out[op++] = (uint8_t)((kt >> 8) | 0x80u);
                out[op++] = (uint8_t)((kt & 0xFFu) | 0x80u);
                ip += 1; continue;
            }
            kt = find_kv16(g_jis0212_enc, ARRLEN(g_jis0212_enc), (uint16_t)u);
            if (kt >= 0) {
                out[op++] = 0x8F;
                out[op++] = (uint8_t)((kt >> 8) | 0x80u);
                out[op++] = (uint8_t)((kt & 0xFFu) | 0x80u);
                ip += 1; continue;
            }
            goto enc_err;
        }

        /* ---- EUC-KR / CP949 / Johab / Big5 / CP950 / Big5-HKSCS ---- */
        if (cid == CJK_BIG5HKSCS) {
            if (u == 0x00CAu || u == 0x00EAu) {
                if (ip + 1 < ilen) {
                    int32_t pk = find_hkscs_pair_enc(u, in[ip + 1]);
                    if (pk >= 0) {
                        out[op++] = (uint8_t)(pk >> 8);
                        out[op++] = (uint8_t)(pk & 0xFF);
                        ip += 2; continue;
                    }
                } else if (!final) {
                    st = (st & 0xFFFFFFFFull) | ((uint64_t)u << 32);
                    ip += 1; continue;
                }
            }
            int32_t v = find_e32(g_hkscs_enc, ARRLEN(g_hkscs_enc), u);
            if (v < 0) { goto enc_err; }
            out[op++] = (uint8_t)(v >> 8);
            out[op++] = (uint8_t)(v & 0xFF);
            ip += 1; continue;
        }
        if (u >= 0x10000u) { goto enc_err; }
        {
            int32_t v = -1;
            if (cid == CJK_EUC_KR) {
                v = find_kv16(g_ksx1001_enc, ARRLEN(g_ksx1001_enc), (uint16_t)u);
                if (v >= 0) { v |= 0x8080; }
                else if (u >= 0xAC00u && u <= 0xD7A3u) {
                    uint32_t s = u - 0xAC00u;
                    uint32_t li = s / (21u * 28u);
                    uint32_t vi = (s / 28u) % 21u;
                    uint32_t ti = s % 28u;
                    out[op++] = 0xA4u; out[op++] = 0xD4u;
                    out[op++] = 0xA4u; out[op++] = g_euckr_leads[li];
                    out[op++] = 0xA4u; out[op++] = (uint8_t)(0xBFu + vi);
                    out[op++] = 0xA4u; out[op++] = g_euckr_tails[ti];
                    ip += 1; continue;
                }
            } else if (cid == CJK_CP949) {
                v = find_kv16(g_cp949_enc, ARRLEN(g_cp949_enc), (uint16_t)u);
            } else if (cid == CJK_JOHAB) {
                v = find_kv16(g_johab_enc, ARRLEN(g_johab_enc), (uint16_t)u);
            } else if (cid == CJK_BIG5) {
                v = find_kv16(g_big5_enc, ARRLEN(g_big5_enc), (uint16_t)u);
            } else if (cid == CJK_CP950) {
                v = find_kv16(g_cp950_enc, ARRLEN(g_cp950_enc), (uint16_t)u);
            }
            if (v < 0) { goto enc_err; }
            out[op++] = (uint8_t)(v >> 8);
            out[op++] = (uint8_t)(v & 0xFF);
            ip += 1; continue;
        }
    }

    /* Emit stateful reset sequence on final chunk. */
    if (final && ip == ilen && op + 4 <= ocap) {
        if (cid == CJK_HZ && (st & 1u)) {
            out[op++] = '~'; out[op++] = '}'; st = 0u;
        } else if (cid == CJK_ISO2022_KR && ((st >> 24) & 1u)) {
            out[op++] = 0x0F;
            st &= ~(1ull << 24);
        } else if (cid >= CJK_ISO2022_JP && cid <= CJK_ISO2022_JP_EXT
            && (st & 0xFFu) != ISO_ASCII) {
            out[op++] = 0x1B; out[op++] = '('; out[op++] = 'B';
            st &= ~0xFFull;
        }
    }

done:
    meta4[0] = ip; meta4[1] = op; meta4[2] = 0; meta4[3] = 0;
    *state = st;
    return 0;

enc_err:
    meta4[0] = ip; meta4[1] = op; meta4[2] = 1; meta4[3] = 0;
    *state = st;
    return -1;
}

int32_t bp_cjk_reset_encode(int32_t cid, uint64_t *state, size_t scap,
    uint8_t *out, size_t ocap) {
    (void)scap;
    uint64_t st = *state;
    size_t op = 0;
    uint32_t pending = (uint32_t)(st >> 32);
    if (pending != 0) {
        st &= 0xFFFFFFFFull;
        if (cid == CJK_BIG5HKSCS) {
            if (pending < 0x80u && op + 1 <= ocap) {
                out[op++] = (uint8_t)pending;
            } else if (op + 2 <= ocap) {
                int32_t sv = find_e32(g_hkscs_enc, ARRLEN(g_hkscs_enc), pending);
                if (sv >= 0) {
                    out[op++] = (uint8_t)(sv >> 8);
                    out[op++] = (uint8_t)(sv & 0xFF);
                }
            }
        } else if (cid == CJK_EUC_JIS_2004 || cid == CJK_EUC_JISX0213
            || cid == CJK_SHIFT_JIS_2004 || cid == CJK_SHIFT_JISX0213
            || cid == CJK_ISO2022_JP_2004 || cid == CJK_ISO2022_JP_3) {
            (void)encode_jis213_single(cid, pending, &st, out, &op, ocap);
        }
    }
    if (cid == CJK_HZ && (st & 1u) && op + 2 <= ocap) {
        out[op++] = '~'; out[op++] = '}';
    } else if (cid == CJK_ISO2022_KR && ((st >> 24) & 1u) && op + 1 <= ocap) {
        out[op++] = 0x0F;
    } else if (cid >= CJK_ISO2022_JP && cid <= CJK_ISO2022_JP_EXT
        && (st & 0xFFu) != ISO_ASCII && op + 3 <= ocap) {
        out[op++] = 0x1B; out[op++] = '('; out[op++] = 'B';
    }
    *state = 0u;
    return (int32_t)op;
}
