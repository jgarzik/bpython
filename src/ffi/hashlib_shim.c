#include <limits.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <openssl/core_names.h>
#include <openssl/crypto.h>
#include <openssl/err.h>
#include <openssl/evp.h>
#include <openssl/params.h>

/* Algorithm IDs matching HALGO_* in src/modules/hashlib_core.blood. */
#define BP_HL_MD5       0
#define BP_HL_SHA1      1
#define BP_HL_SHA224    2
#define BP_HL_SHA256    3
#define BP_HL_SHA384    4
#define BP_HL_SHA512    5
#define BP_HL_SHA3_224  6
#define BP_HL_SHA3_256  7
#define BP_HL_SHA3_384  8
#define BP_HL_SHA3_512  9
#define BP_HL_SHAKE_128 10
#define BP_HL_SHAKE_256 11
#define BP_HL_BLAKE2B    12
#define BP_HL_BLAKE2S    13
#define BP_HL_RIPEMD160  14
#define BP_HL_SHA512_224 15
#define BP_HL_SHA512_256 16
#define BP_HL_SM3        17
#define BP_HL_MD5_SHA1   18

static const char *bp_hl_evp_name(int32_t algo) {
    switch (algo) {
        case BP_HL_MD5:        return "MD5";
        case BP_HL_SHA1:       return "SHA1";
        case BP_HL_SHA224:     return "SHA224";
        case BP_HL_SHA256:     return "SHA256";
        case BP_HL_SHA384:     return "SHA384";
        case BP_HL_SHA512:     return "SHA512";
        case BP_HL_SHA3_224:   return "SHA3-224";
        case BP_HL_SHA3_256:   return "SHA3-256";
        case BP_HL_SHA3_384:   return "SHA3-384";
        case BP_HL_SHA3_512:   return "SHA3-512";
        case BP_HL_SHAKE_128:  return "SHAKE128";
        case BP_HL_SHAKE_256:  return "SHAKE256";
        case BP_HL_BLAKE2B:    return "BLAKE2B512";
        case BP_HL_BLAKE2S:    return "BLAKE2S256";
        case BP_HL_RIPEMD160:  return "RIPEMD160";
        case BP_HL_SHA512_224: return "SHA512-224";
        case BP_HL_SHA512_256: return "SHA512-256";
        case BP_HL_SM3:        return "SM3";
        case BP_HL_MD5_SHA1:   return "MD5-SHA1";
        default:               return NULL;
    }
}

static const EVP_MD *bp_hl_evp_md(int32_t algo) {
    switch (algo) {
        case BP_HL_MD5:        return EVP_md5();
        case BP_HL_SHA1:       return EVP_sha1();
        case BP_HL_SHA224:     return EVP_sha224();
        case BP_HL_SHA256:     return EVP_sha256();
        case BP_HL_SHA384:     return EVP_sha384();
        case BP_HL_SHA512:     return EVP_sha512();
        case BP_HL_SHA3_224:   return EVP_sha3_224();
        case BP_HL_SHA3_256:   return EVP_sha3_256();
        case BP_HL_SHA3_384:   return EVP_sha3_384();
        case BP_HL_SHA3_512:   return EVP_sha3_512();
        case BP_HL_SHAKE_128:  return EVP_shake128();
        case BP_HL_SHAKE_256:  return EVP_shake256();
        case BP_HL_BLAKE2B:    return EVP_blake2b512();
        case BP_HL_BLAKE2S:    return EVP_blake2s256();
        case BP_HL_RIPEMD160:  return EVP_ripemd160();
        case BP_HL_SHA512_224: return EVP_sha512_224();
        case BP_HL_SHA512_256: return EVP_sha512_256();
        case BP_HL_SM3:        return EVP_sm3();
        case BP_HL_MD5_SHA1:   return EVP_md5_sha1();
        default:               return NULL;
    }
}

/* ---- Streaming EVP_MD_CTX ---------------------------------------------- */

uint64_t bp_hl_new(int32_t algo) {
    const EVP_MD *md = bp_hl_evp_md(algo);
    if (!md) {
        return 0;
    }
    EVP_MD_CTX *ctx = EVP_MD_CTX_new();
    if (!ctx) {
        ERR_clear_error();
        return 0;
    }
    if (EVP_DigestInit_ex2(ctx, md, NULL) != 1) {
        EVP_MD_CTX_free(ctx);
        ERR_clear_error();
        return 0;
    }
    return (uint64_t)(uintptr_t)ctx;
}

void bp_hl_free(uint64_t handle) {
    if (!handle) {
        return;
    }
    EVP_MD_CTX_free((EVP_MD_CTX *)(uintptr_t)handle);
}

int32_t bp_hl_update(uint64_t handle, const uint8_t *data, size_t len) {
    if (!handle) {
        return -1;
    }
    if (len == 0) {
        return 0;
    }
    EVP_MD_CTX *ctx = (EVP_MD_CTX *)(uintptr_t)handle;
    if (EVP_DigestUpdate(ctx, data, len) != 1) {
        ERR_clear_error();
        return -1;
    }
    return 0;
}

uint64_t bp_hl_copy(uint64_t handle) {
    if (!handle) {
        return 0;
    }
    EVP_MD_CTX *src = (EVP_MD_CTX *)(uintptr_t)handle;
    EVP_MD_CTX *dst = EVP_MD_CTX_new();
    if (!dst) {
        ERR_clear_error();
        return 0;
    }
    if (EVP_MD_CTX_copy_ex(dst, src) != 1) {
        EVP_MD_CTX_free(dst);
        ERR_clear_error();
        return 0;
    }
    return (uint64_t)(uintptr_t)dst;
}

int32_t bp_hl_digest(uint64_t handle, uint8_t *dst, size_t len) {
    if (!handle) {
        return -1;
    }
    EVP_MD_CTX *src = (EVP_MD_CTX *)(uintptr_t)handle;
    EVP_MD_CTX *tmp = EVP_MD_CTX_new();
    if (!tmp) {
        ERR_clear_error();
        return -1;
    }
    if (EVP_MD_CTX_copy_ex(tmp, src) != 1) {
        EVP_MD_CTX_free(tmp);
        ERR_clear_error();
        return -1;
    }
    unsigned char buf[EVP_MAX_MD_SIZE];
    unsigned int outl = 0;
    int ok = EVP_DigestFinal_ex(tmp, buf, &outl);
    EVP_MD_CTX_free(tmp);
    if (ok != 1) {
        ERR_clear_error();
        return -1;
    }
    size_t copy = (size_t)outl < len ? (size_t)outl : len;
    if (copy > 0) {
        memcpy(dst, buf, copy);
    }
    return (int32_t)outl;
}

int32_t bp_hl_digest_xof(uint64_t handle, uint8_t *dst, size_t len) {
    if (!handle) {
        return -1;
    }
    EVP_MD_CTX *src = (EVP_MD_CTX *)(uintptr_t)handle;
    EVP_MD_CTX *tmp = EVP_MD_CTX_new();
    if (!tmp) {
        ERR_clear_error();
        return -1;
    }
    if (EVP_MD_CTX_copy_ex(tmp, src) != 1) {
        EVP_MD_CTX_free(tmp);
        ERR_clear_error();
        return -1;
    }
    int ok = EVP_DigestFinalXOF(tmp, dst, len);
    EVP_MD_CTX_free(tmp);
    if (ok != 1) {
        ERR_clear_error();
        return -1;
    }
    return 0;
}

/* ---- Streaming OpenSSL 3 EVP_MAC HMAC ---------------------------------- */

typedef struct {
    EVP_MAC *mac;
    EVP_MAC_CTX *ctx;
} bp_hm_ctx_t;

uint64_t bp_hl_hmac_new(int32_t algo, const uint8_t *key, size_t key_len) {
    const char *digest = bp_hl_evp_name(algo);
    if (!digest) {
        return 0;
    }
    bp_hm_ctx_t *hm = (bp_hm_ctx_t *)calloc(1, sizeof(bp_hm_ctx_t));
    if (!hm) {
        return 0;
    }
    hm->mac = EVP_MAC_fetch(NULL, "HMAC", NULL);
    if (!hm->mac) {
        free(hm);
        ERR_clear_error();
        return 0;
    }
    hm->ctx = EVP_MAC_CTX_new(hm->mac);
    if (!hm->ctx) {
        EVP_MAC_free(hm->mac);
        free(hm);
        ERR_clear_error();
        return 0;
    }
    OSSL_PARAM params[2];
    params[0] = OSSL_PARAM_construct_utf8_string(
        OSSL_MAC_PARAM_DIGEST, (char *)(uintptr_t)digest, 0);
    params[1] = OSSL_PARAM_construct_end();
    const uint8_t empty = 0;
    const uint8_t *kptr = key_len > 0 ? key : &empty;
    if (EVP_MAC_init(hm->ctx, kptr, key_len, params) != 1) {
        EVP_MAC_CTX_free(hm->ctx);
        EVP_MAC_free(hm->mac);
        free(hm);
        ERR_clear_error();
        return 0;
    }
    return (uint64_t)(uintptr_t)hm;
}

void bp_hl_hmac_free(uint64_t handle) {
    if (!handle) {
        return;
    }
    bp_hm_ctx_t *hm = (bp_hm_ctx_t *)(uintptr_t)handle;
    EVP_MAC_CTX_free(hm->ctx);
    EVP_MAC_free(hm->mac);
    free(hm);
}

int32_t bp_hl_hmac_update(uint64_t handle, const uint8_t *data, size_t len) {
    if (!handle) {
        return -1;
    }
    if (len == 0) {
        return 0;
    }
    bp_hm_ctx_t *hm = (bp_hm_ctx_t *)(uintptr_t)handle;
    if (EVP_MAC_update(hm->ctx, data, len) != 1) {
        ERR_clear_error();
        return -1;
    }
    return 0;
}

uint64_t bp_hl_hmac_copy(uint64_t handle) {
    if (!handle) {
        return 0;
    }
    bp_hm_ctx_t *src = (bp_hm_ctx_t *)(uintptr_t)handle;
    bp_hm_ctx_t *dst = (bp_hm_ctx_t *)calloc(1, sizeof(bp_hm_ctx_t));
    if (!dst) {
        return 0;
    }
    if (EVP_MAC_up_ref(src->mac) != 1) {
        free(dst);
        ERR_clear_error();
        return 0;
    }
    dst->mac = src->mac;
    dst->ctx = EVP_MAC_CTX_dup(src->ctx);
    if (!dst->ctx) {
        EVP_MAC_free(dst->mac);
        free(dst);
        ERR_clear_error();
        return 0;
    }
    return (uint64_t)(uintptr_t)dst;
}

int32_t bp_hl_hmac_digest(uint64_t handle, uint8_t *dst, size_t len) {
    if (!handle) {
        return -1;
    }
    bp_hm_ctx_t *hm = (bp_hm_ctx_t *)(uintptr_t)handle;
    EVP_MAC_CTX *tmp = EVP_MAC_CTX_dup(hm->ctx);
    if (!tmp) {
        ERR_clear_error();
        return -1;
    }
    unsigned char buf[EVP_MAX_MD_SIZE];
    size_t outl = 0;
    int ok = EVP_MAC_final(tmp, buf, &outl, sizeof(buf));
    EVP_MAC_CTX_free(tmp);
    if (ok != 1) {
        ERR_clear_error();
        return -1;
    }
    size_t copy = outl < len ? outl : len;
    if (copy > 0) {
        memcpy(dst, buf, copy);
    }
    return (int32_t)outl;
}

int32_t bp_hl_hmac_oneshot(int32_t algo, const uint8_t *key, size_t key_len,
                           const uint8_t *msg, size_t msg_len,
                           uint8_t *dst, size_t dst_len) {
    const char *digest = bp_hl_evp_name(algo);
    if (!digest) {
        return -1;
    }
    const uint8_t empty = 0;
    const uint8_t *kptr = key_len > 0 ? key : &empty;
    const uint8_t *mptr = msg_len > 0 ? msg : &empty;
    size_t outl = 0;
    if (!EVP_Q_mac(NULL, "HMAC", NULL, digest, NULL, kptr, key_len,
                   mptr, msg_len, dst, dst_len, &outl)) {
        ERR_clear_error();
        return -1;
    }
    return (int32_t)outl;
}

/* ---- PBKDF2-HMAC & scrypt KDFs ----------------------------------------- */

/* The provider's default SHAKE size can differ from the legacy EVP
 * descriptor. Python uses the fetched size when dklen is omitted. */
int32_t bp_hl_provider_size(int32_t algo) {
    const char *name = bp_hl_evp_name(algo);
    if (!name) return -1;
    EVP_MD *md = EVP_MD_fetch(NULL, name, NULL);
    if (!md) {
        ERR_clear_error();
        return -1;
    }
    int size = EVP_MD_get_size(md);
    EVP_MD_free(md);
    return size;
}

int32_t bp_hl_pbkdf2_hmac(int32_t algo, const uint8_t *pw, size_t pw_len,
                          const uint8_t *salt, size_t salt_len,
                          int32_t iters, uint8_t *dst, size_t dklen) {
    const EVP_MD *md = bp_hl_evp_md(algo);
    if (!md || pw_len > (size_t)INT_MAX || salt_len > (size_t)INT_MAX
        || dklen > (size_t)INT_MAX) {
        return -1;
    }
    const char empty = 0;
    const char *pptr = pw_len > 0 ? (const char *)pw : &empty;
    const unsigned char *sptr = salt_len > 0 ? salt : (const unsigned char *)&empty;
    int ok = PKCS5_PBKDF2_HMAC(pptr, (int)pw_len, sptr, (int)salt_len,
                               (int)iters, md, (int)dklen, dst);
    if (ok != 1) {
        ERR_clear_error();
        return -1;
    }
    return 0;
}

int32_t bp_hl_scrypt(const uint8_t *pw, size_t pw_len,
                     const uint8_t *salt, size_t salt_len,
                     uint64_t n, uint64_t r, uint64_t p, uint64_t maxmem,
                     uint8_t *dst, size_t dklen) {
    const char empty = 0;
    const char *pptr = pw_len > 0 ? (const char *)pw : &empty;
    const unsigned char *sptr = salt_len > 0 ? salt : (const unsigned char *)&empty;
    int ok = EVP_PBE_scrypt(pptr, pw_len, sptr, salt_len, n, r, p, maxmem,
                            dst, dklen);
    if (ok != 1) {
        ERR_clear_error();
        return -1;
    }
    return 0;
}

int32_t bp_hl_const_eq(const uint8_t *a, size_t alen,
                       const uint8_t *b, size_t blen) {
    if (alen != blen) {
        return 0;
    }
    if (alen == 0) {
        return 1;
    }
    return CRYPTO_memcmp(a, b, alen) == 0 ? 1 : 0;
}
