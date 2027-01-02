#define _POSIX_C_SOURCE 200809L

#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <openssl/bio.h>
#include <openssl/dh.h>
#include <openssl/err.h>
#include <openssl/objects.h>
#include <openssl/pem.h>
#include <openssl/rand.h>
#include <openssl/ssl.h>
#include <openssl/x509.h>
#include <openssl/x509v3.h>
#include <pthread.h>
#include <signal.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <unistd.h>

#include "distrusted_spki.h"

/* Return status codes for SSL operations */
#define BP_SSL_OK          0
#define BP_SSL_WANT_READ   2
#define BP_SSL_WANT_WRITE  3
#define BP_SSL_SYSCALL     5
#define BP_SSL_ZERO_RETURN 6
#define BP_SSL_EOF         8
#define BP_SSL_ERR_SSL     1
#define BP_SSL_ERR_CERT    9
#define BP_SSL_ERR_MEM     10
#define BP_SSL_ERR_SNI     11
#define BP_SSL_ERR_OS      12

/* Handshake coroutine events */
#define BSSL_EV_DONE 0
#define BSSL_EV_SNI  1

/* Protocols matching CPython _ssl */
#define PY_PROTO_TLS_GENERIC 2
#define PY_PROTO_TLSv1       3
#define PY_PROTO_TLSv1_1     4
#define PY_PROTO_TLSv1_2     5
#define PY_PROTO_TLS_CLIENT  16
#define PY_PROTO_TLS_SERVER  17

typedef struct bp_ssl_ctx bp_ssl_ctx_t;
typedef struct bp_ssl_obj bp_ssl_obj_t;

struct bp_ssl_ctx {
    SSL_CTX *ctx;
    uint64_t id;
    pthread_mutex_t mu;
    int refcnt;
    int protocol;
    int verify_mode;
    int check_hostname;
    int post_handshake_auth;
    unsigned int host_flags;
    int has_sni_cb;
    int has_msg_cb;
    FILE *keylog_fp;
    uint8_t *alpn_protos;
    size_t alpn_len;
};

typedef struct {
    BIO *bio;
    int eof_written;
} bp_ssl_mbio_t;

typedef struct {
    SSL_SESSION *sess;
    uint64_t ctx_id;
} bp_ssl_sess_t;

/* Dynamic staging buffer (declared early so bp_ssl_obj can hold msg_buf). */
typedef struct {
    uint8_t *data;
    size_t cap;
    size_t len;
} bp_sbuf_t;

struct bp_ssl_obj {
    SSL *ssl;
    bp_ssl_ctx_t *ctx;
    int is_socket;
    int fd;
    int server_side;

    /* Last error details */
    int32_t last_rc;
    int32_t last_verify_code;
    char last_lib[64];
    char last_reason[128];
    char last_msg[256];

    /* Handshake coroutine state (used when server_side && ctx->has_sni_cb) */
    pthread_t worker;
    int worker_active;
    pthread_mutex_t mu;
    pthread_cond_t cv_to_blood;
    pthread_cond_t cv_to_c;
    int hs_state; /* 0=idle, 1=c_run, 2=ev_ready, 3=reply_ready, 4=done */
    int32_t hs_ev;
    char sni_name[512];
    int32_t sni_has_name;
    int32_t sni_reply_alert; /* -1 = OK, >= 0 = alert code */
    int32_t sni_abort;

    /* Buffered TLS protocol messages for _msg_callback */
    pthread_mutex_t msg_mu;
    bp_sbuf_t msg_buf;
    int32_t msg_count;

    /* Staging buffer for cert decode / ciphers / etc. */
    uint8_t *buf;
    size_t buf_cap;
    size_t buf_len;
};

/* ---- Dynamic staging buffer helpers ------------------------------------ */

static int sbuf_reserve(bp_sbuf_t *b, size_t more) {
    if (more > SIZE_MAX - b->len) return 0;
    size_t need = b->len + more;
    if (need <= b->cap) return 1;
    size_t ncap = b->cap ? b->cap : 512;
    while (ncap < need) {
        if (ncap > SIZE_MAX / 2) { ncap = need; break; }
        ncap *= 2;
    }
    uint8_t *p = (uint8_t *)realloc(b->data, ncap);
    if (!p) return 0;
    b->data = p;
    b->cap = ncap;
    return 1;
}

static void sbuf_put_i32(bp_sbuf_t *b, int32_t v) {
    if (!sbuf_reserve(b, 4)) return;
    uint32_t u = (uint32_t)v;
    b->data[b->len++] = (uint8_t)(u & 0xFF);
    b->data[b->len++] = (uint8_t)((u >> 8) & 0xFF);
    b->data[b->len++] = (uint8_t)((u >> 16) & 0xFF);
    b->data[b->len++] = (uint8_t)((u >> 24) & 0xFF);
}

static void sbuf_put_strn(bp_sbuf_t *b, const char *s, int len) {
    if (!s) { sbuf_put_i32(b, -1); return; }
    if (len < 0) len = 0;
    if (!sbuf_reserve(b, 4 + (size_t)len)) return;
    uint32_t u = (uint32_t)len;
    b->data[b->len++] = (uint8_t)(u & 0xFF);
    b->data[b->len++] = (uint8_t)((u >> 8) & 0xFF);
    b->data[b->len++] = (uint8_t)((u >> 16) & 0xFF);
    b->data[b->len++] = (uint8_t)((u >> 24) & 0xFF);
    if (len > 0) {
        memcpy(b->data + b->len, s, (size_t)len);
        b->len += (size_t)len;
    }
}

static void sbuf_put_cstr(bp_sbuf_t *b, const char *s) {
    if (!s) { sbuf_put_i32(b, -1); return; }
    sbuf_put_strn(b, s, (int)strlen(s));
}

static void sbuf_put_asn1_str(bp_sbuf_t *b, const ASN1_STRING *s) {
    if (!s) { sbuf_put_strn(b, "", 0); return; }
    const unsigned char *p = ASN1_STRING_get0_data(s);
    int len = ASN1_STRING_length(s);
    if (!p || len <= 0) { sbuf_put_strn(b, "", 0); return; }
    sbuf_put_strn(b, (const char *)p, len);
}

/* ---- X509 certificate serialization ------------------------------------ */

static void sbuf_put_x509_name(bp_sbuf_t *b, X509_NAME *nm) {
    if (!nm) { sbuf_put_i32(b, 0); return; }
    int count = X509_NAME_entry_count(nm);
    /* Count distinct RDN sets */
    int nsets = 0;
    int prev_set = -1;
    for (int i = 0; i < count; i++) {
        X509_NAME_ENTRY *e = X509_NAME_get_entry(nm, i);
        int cur_set = X509_NAME_ENTRY_set(e);
        if (i == 0 || cur_set != prev_set) {
            nsets++;
            prev_set = cur_set;
        }
    }
    sbuf_put_i32(b, (int32_t)nsets);
    int i = 0;
    while (i < count) {
        X509_NAME_ENTRY *e0 = X509_NAME_get_entry(nm, i);
        int cur_set = X509_NAME_ENTRY_set(e0);
        int j = i;
        while (j < count && X509_NAME_ENTRY_set(X509_NAME_get_entry(nm, j)) == cur_set) {
            j++;
        }
        sbuf_put_i32(b, (int32_t)(j - i));
        for (int k = i; k < j; k++) {
            X509_NAME_ENTRY *e = X509_NAME_get_entry(nm, k);
            ASN1_OBJECT *obj = X509_NAME_ENTRY_get_object(e);
            int nid = OBJ_obj2nid(obj);
            char objbuf[128];
            const char *key = NULL;
            if (nid != NID_undef) {
                key = OBJ_nid2ln(nid);
            }
            if (!key) {
                OBJ_obj2txt(objbuf, sizeof(objbuf), obj, 1);
                key = objbuf;
            }
            sbuf_put_cstr(b, key);
            ASN1_STRING *val = X509_NAME_ENTRY_get_data(e);
            unsigned char *utf8 = NULL;
            int ulen = ASN1_STRING_to_UTF8(&utf8, val);
            if (ulen >= 0 && utf8) {
                sbuf_put_strn(b, (const char *)utf8, ulen);
                OPENSSL_free(utf8);
            } else {
                sbuf_put_cstr(b, "");
            }
        }
        i = j;
    }
}

static void sbuf_put_asn1_time(bp_sbuf_t *b, const ASN1_TIME *t) {
    if (!t) { sbuf_put_cstr(b, NULL); return; }
    BIO *bio = BIO_new(BIO_s_mem());
    if (!bio) { sbuf_put_cstr(b, NULL); return; }
    ASN1_TIME_print(bio, t);
    char *p = NULL;
    long n = BIO_get_mem_data(bio, &p);
    if (p && n > 0) {
        sbuf_put_strn(b, p, (int)n);
    } else {
        sbuf_put_cstr(b, "");
    }
    BIO_free(bio);
}

static void sbuf_put_x509(bp_sbuf_t *b, X509 *cert) {
    if (!cert) { sbuf_put_i32(b, 0); return; }
    sbuf_put_i32(b, 1);
    sbuf_put_x509_name(b, X509_get_subject_name(cert));
    sbuf_put_x509_name(b, X509_get_issuer_name(cert));
    sbuf_put_i32(b, (int32_t)(X509_get_version(cert) + 1));

    /* Serial number uppercase hex (even length, e.g. "00" for 0, matching CPython) */
    const ASN1_INTEGER *serial = X509_get0_serialNumber(cert);
    BIGNUM *bn = ASN1_INTEGER_to_BN(serial, NULL);
    if (bn) {
        char *hex = BN_bn2hex(bn);
        if (hex) {
            size_t hlen = strlen(hex);
            if (hex[0] != '-' && hlen % 2 == 1) {
                char *padded = (char *)malloc(hlen + 2);
                if (padded) {
                    padded[0] = '0';
                    memcpy(padded + 1, hex, hlen + 1);
                    sbuf_put_cstr(b, padded);
                    free(padded);
                } else {
                    sbuf_put_cstr(b, hex);
                }
            } else {
                sbuf_put_cstr(b, hex);
            }
            OPENSSL_free(hex);
        } else {
            sbuf_put_cstr(b, "");
        }
        BN_free(bn);
    } else {
        sbuf_put_cstr(b, "");
    }

    sbuf_put_asn1_time(b, X509_get0_notBefore(cert));
    sbuf_put_asn1_time(b, X509_get0_notAfter(cert));

    /* subjectAltName: each entry is (kind: i32, key: str, val: str|x509_name) */
    GENERAL_NAMES *sans = (GENERAL_NAMES *)X509_get_ext_d2i(
        cert, NID_subject_alt_name, NULL, NULL);
    if (!sans) {
        sbuf_put_i32(b, 0);
    } else {
        int nsan = sk_GENERAL_NAME_num(sans);
        sbuf_put_i32(b, (int32_t)nsan);
        for (int i = 0; i < nsan; i++) {
            GENERAL_NAME *gn = sk_GENERAL_NAME_value(sans, i);
            if (!gn) {
                sbuf_put_i32(b, 0);
                sbuf_put_cstr(b, "othername");
                sbuf_put_cstr(b, "<unsupported>");
                continue;
            }
            if (gn->type == GEN_DNS) {
                sbuf_put_i32(b, 0);
                sbuf_put_cstr(b, "DNS");
                sbuf_put_asn1_str(b, gn->d.dNSName);
            } else if (gn->type == GEN_EMAIL) {
                sbuf_put_i32(b, 0);
                sbuf_put_cstr(b, "email");
                sbuf_put_asn1_str(b, gn->d.rfc822Name);
            } else if (gn->type == GEN_URI) {
                sbuf_put_i32(b, 0);
                sbuf_put_cstr(b, "URI");
                sbuf_put_asn1_str(b, gn->d.uniformResourceIdentifier);
            } else if (gn->type == GEN_IPADD) {
                sbuf_put_i32(b, 0);
                sbuf_put_cstr(b, "IP Address");
                const unsigned char *ip = gn->d.iPAddress
                    ? ASN1_STRING_get0_data(gn->d.iPAddress) : NULL;
                int iplen = gn->d.iPAddress
                    ? ASN1_STRING_length(gn->d.iPAddress) : 0;
                char ipbuf[64];
                if (ip && iplen == 4) {
                    snprintf(ipbuf, sizeof(ipbuf), "%u.%u.%u.%u",
                             ip[0], ip[1], ip[2], ip[3]);
                    sbuf_put_cstr(b, ipbuf);
                } else if (ip && iplen == 16) {
                    snprintf(ipbuf, sizeof(ipbuf),
                             "%X:%X:%X:%X:%X:%X:%X:%X",
                             (ip[0]<<8)|ip[1], (ip[2]<<8)|ip[3],
                             (ip[4]<<8)|ip[5], (ip[6]<<8)|ip[7],
                             (ip[8]<<8)|ip[9], (ip[10]<<8)|ip[11],
                             (ip[12]<<8)|ip[13], (ip[14]<<8)|ip[15]);
                    sbuf_put_cstr(b, ipbuf);
                } else {
                    sbuf_put_cstr(b, "<invalid>");
                }
            } else if (gn->type == GEN_DIRNAME) {
                sbuf_put_i32(b, 1);
                sbuf_put_cstr(b, "DirName");
                sbuf_put_x509_name(b, gn->d.dirn);
            } else if (gn->type == GEN_RID) {
                char oidbuf[128];
                oidbuf[0] = '\0';
                if (gn->d.rid) {
                    if (OBJ_obj2txt(oidbuf, sizeof(oidbuf), gn->d.rid, 1) < 0) {
                        oidbuf[0] = '\0';
                    }
                }
                sbuf_put_i32(b, 0);
                sbuf_put_cstr(b, "Registered ID");
                sbuf_put_cstr(b, oidbuf);
            } else if (gn->type == GEN_OTHERNAME) {
                sbuf_put_i32(b, 0);
                sbuf_put_cstr(b, "othername");
                sbuf_put_cstr(b, "<unsupported>");
            } else if (gn->type == GEN_X400) {
                sbuf_put_i32(b, 0);
                sbuf_put_cstr(b, "X400Name");
                sbuf_put_cstr(b, "<unsupported>");
            } else if (gn->type == GEN_EDIPARTY) {
                sbuf_put_i32(b, 0);
                sbuf_put_cstr(b, "EdiPartyName");
                sbuf_put_cstr(b, "<unsupported>");
            } else {
                sbuf_put_i32(b, 0);
                sbuf_put_cstr(b, "othername");
                sbuf_put_cstr(b, "<unsupported>");
            }
        }
        GENERAL_NAMES_free(sans);
    }

    /* Authority Information Access: OCSP and caIssuers */
    AUTHORITY_INFO_ACCESS *aia = (AUTHORITY_INFO_ACCESS *)X509_get_ext_d2i(
        cert, NID_info_access, NULL, NULL);
    if (!aia) {
        sbuf_put_i32(b, 0); /* OCSP count */
        sbuf_put_i32(b, 0); /* caIssuers count */
    } else {
        int naia = sk_ACCESS_DESCRIPTION_num(aia);
        int nocsp = 0, nca = 0;
        for (int i = 0; i < naia; i++) {
            ACCESS_DESCRIPTION *ad = sk_ACCESS_DESCRIPTION_value(aia, i);
            if (!ad || !ad->method || !ad->location ||
                ad->location->type != GEN_URI ||
                !ad->location->d.uniformResourceIdentifier) continue;
            int nid = OBJ_obj2nid(ad->method);
            if (nid == NID_ad_OCSP) nocsp++;
            else if (nid == NID_ad_ca_issuers) nca++;
        }
        sbuf_put_i32(b, (int32_t)nocsp);
        for (int i = 0; i < naia; i++) {
            ACCESS_DESCRIPTION *ad = sk_ACCESS_DESCRIPTION_value(aia, i);
            if (!ad || !ad->method || !ad->location ||
                ad->location->type != GEN_URI ||
                !ad->location->d.uniformResourceIdentifier) continue;
            if (OBJ_obj2nid(ad->method) == NID_ad_OCSP) {
                sbuf_put_asn1_str(b, ad->location->d.uniformResourceIdentifier);
            }
        }
        sbuf_put_i32(b, (int32_t)nca);
        for (int i = 0; i < naia; i++) {
            ACCESS_DESCRIPTION *ad = sk_ACCESS_DESCRIPTION_value(aia, i);
            if (!ad || !ad->method || !ad->location ||
                ad->location->type != GEN_URI ||
                !ad->location->d.uniformResourceIdentifier) continue;
            if (OBJ_obj2nid(ad->method) == NID_ad_ca_issuers) {
                sbuf_put_asn1_str(b, ad->location->d.uniformResourceIdentifier);
            }
        }
        AUTHORITY_INFO_ACCESS_free(aia);
    }

    /* crlDistributionPoints (guarding NULL distpoint / fullname for CVE-2019-5010) */
    CRL_DIST_POINTS *crldp = (CRL_DIST_POINTS *)X509_get_ext_d2i(
        cert, NID_crl_distribution_points, NULL, NULL);
    if (!crldp) {
        sbuf_put_i32(b, 0);
    } else {
        int ndp = sk_DIST_POINT_num(crldp);
        int ncrl = 0;
        for (int i = 0; i < ndp; i++) {
            DIST_POINT *dp = sk_DIST_POINT_value(crldp, i);
            if (!dp || !dp->distpoint || dp->distpoint->type != 0) continue;
            GENERAL_NAMES *gens = dp->distpoint->name.fullname;
            if (!gens) continue;
            int ng = sk_GENERAL_NAME_num(gens);
            for (int j = 0; j < ng; j++) {
                GENERAL_NAME *gn = sk_GENERAL_NAME_value(gens, j);
                if (gn && gn->type == GEN_URI && gn->d.uniformResourceIdentifier) {
                    ncrl++;
                }
            }
        }
        sbuf_put_i32(b, (int32_t)ncrl);
        for (int i = 0; i < ndp; i++) {
            DIST_POINT *dp = sk_DIST_POINT_value(crldp, i);
            if (!dp || !dp->distpoint || dp->distpoint->type != 0) continue;
            GENERAL_NAMES *gens = dp->distpoint->name.fullname;
            if (!gens) continue;
            int ng = sk_GENERAL_NAME_num(gens);
            for (int j = 0; j < ng; j++) {
                GENERAL_NAME *gn = sk_GENERAL_NAME_value(gens, j);
                if (gn && gn->type == GEN_URI && gn->d.uniformResourceIdentifier) {
                    ASN1_STRING *u = gn->d.uniformResourceIdentifier;
                    sbuf_put_strn(b, (const char *)ASN1_STRING_get0_data(u),
                                  ASN1_STRING_length(u));
                }
            }
        }
        CRL_DIST_POINTS_free(crldp);
    }
}

int32_t bp_ssl_decode_cert_der(const uint8_t *der, size_t dlen,
                               uint8_t *buf, size_t cap) {
    if (!der || dlen == 0) return -1;
    const unsigned char *p = der;
    X509 *cert = d2i_X509(NULL, &p, (long)dlen);
    if (!cert) { ERR_clear_error(); return -1; }
    bp_sbuf_t sb = {0};
    sbuf_put_x509(&sb, cert);
    X509_free(cert);
    size_t cpy = (sb.len < cap) ? sb.len : cap;
    if (cpy > 0 && buf) memcpy(buf, sb.data, cpy);
    int32_t total = (sb.len > (size_t)INT32_MAX) ? -1 : (int32_t)sb.len;
    free(sb.data);
    return total;
}

int32_t bp_ssl_der_to_pem(const uint8_t *der, size_t dlen,
                          uint8_t *buf, size_t cap) {
    if (!der || dlen == 0) return -1;
    const unsigned char *p = der;
    X509 *cert = d2i_X509(NULL, &p, (long)dlen);
    if (!cert) { ERR_clear_error(); return -1; }
    BIO *bio = BIO_new(BIO_s_mem());
    if (!bio) { X509_free(cert); return -1; }
    int ok = PEM_write_bio_X509(bio, cert);
    X509_free(cert);
    if (!ok) { BIO_free(bio); ERR_clear_error(); return -1; }
    char *mem = NULL;
    long n = BIO_get_mem_data(bio, &mem);
    if (n <= 0 || !mem) { BIO_free(bio); return -1; }
    size_t cpy = ((size_t)n < cap) ? (size_t)n : cap;
    if (cpy > 0 && buf) memcpy(buf, mem, cpy);
    int32_t total = (n > (long)INT32_MAX) ? -1 : (int32_t)n;
    BIO_free(bio);
    return total;
}

int32_t bp_ssl_cert_subject_str(const uint8_t *der, size_t dlen,
                                uint8_t *buf, size_t cap) {
    if (!der || dlen == 0) return -1;
    const unsigned char *p = der;
    X509 *cert = d2i_X509(NULL, &p, (long)dlen);
    if (!cert) { ERR_clear_error(); return -1; }
    BIO *bio = BIO_new(BIO_s_mem());
    if (!bio) { X509_free(cert); return -1; }
    X509_NAME *subj = X509_get_subject_name(cert);
    if (subj) {
        X509_NAME_print_ex(bio, subj, 0, XN_FLAG_RFC2253);
    }
    X509_free(cert);
    char *mem = NULL;
    long n = BIO_get_mem_data(bio, &mem);
    if (n < 0) n = 0;
    size_t cpy = ((size_t)n < cap) ? (size_t)n : cap;
    if (cpy > 0 && buf && mem) memcpy(buf, mem, cpy);
    int32_t total = (n > (long)INT32_MAX) ? -1 : (int32_t)n;
    BIO_free(bio);
    return total;
}

/* ---- Module info & constants ------------------------------------------- */

typedef struct { const char *name; int64_t val; } bp_ssl_const_t;

static const bp_ssl_const_t g_ssl_consts[] = {
    {"CERT_NONE", 0},
    {"CERT_OPTIONAL", 1},
    {"CERT_REQUIRED", 2},

    {"PROTOCOL_TLS", PY_PROTO_TLS_GENERIC},
    {"PROTOCOL_SSLv23", PY_PROTO_TLS_GENERIC},
    {"PROTOCOL_TLSv1", PY_PROTO_TLSv1},
    {"PROTOCOL_TLSv1_1", PY_PROTO_TLSv1_1},
    {"PROTOCOL_TLSv1_2", PY_PROTO_TLSv1_2},
    {"PROTOCOL_TLS_CLIENT", PY_PROTO_TLS_CLIENT},
    {"PROTOCOL_TLS_SERVER", PY_PROTO_TLS_SERVER},

    {"PROTO_MINIMUM_SUPPORTED", -2},
    {"PROTO_SSLv3", SSL3_VERSION},
    {"PROTO_TLSv1", TLS1_VERSION},
    {"PROTO_TLSv1_1", TLS1_1_VERSION},
    {"PROTO_TLSv1_2", TLS1_2_VERSION},
    {"PROTO_TLSv1_3", TLS1_3_VERSION},
    {"PROTO_MAXIMUM_SUPPORTED", -1},

    {"SSL_ERROR_SSL", SSL_ERROR_SSL},
    {"SSL_ERROR_WANT_READ", SSL_ERROR_WANT_READ},
    {"SSL_ERROR_WANT_WRITE", SSL_ERROR_WANT_WRITE},
    {"SSL_ERROR_WANT_X509_LOOKUP", SSL_ERROR_WANT_X509_LOOKUP},
    {"SSL_ERROR_SYSCALL", SSL_ERROR_SYSCALL},
    {"SSL_ERROR_ZERO_RETURN", SSL_ERROR_ZERO_RETURN},
    {"SSL_ERROR_WANT_CONNECT", SSL_ERROR_WANT_CONNECT},
    {"SSL_ERROR_EOF", 8},
    {"SSL_ERROR_INVALID_ERROR_CODE", 10},

    {"OP_ALL", (int64_t)SSL_OP_ALL},
    {"OP_NO_SSLv2", (int64_t)SSL_OP_NO_SSLv2},
    {"OP_NO_SSLv3", (int64_t)SSL_OP_NO_SSLv3},
    {"OP_NO_TLSv1", (int64_t)SSL_OP_NO_TLSv1},
    {"OP_NO_TLSv1_1", (int64_t)SSL_OP_NO_TLSv1_1},
    {"OP_NO_TLSv1_2", (int64_t)SSL_OP_NO_TLSv1_2},
    {"OP_NO_TLSv1_3", (int64_t)SSL_OP_NO_TLSv1_3},
    {"OP_CIPHER_SERVER_PREFERENCE", (int64_t)SSL_OP_CIPHER_SERVER_PREFERENCE},
    {"OP_SINGLE_DH_USE", (int64_t)SSL_OP_SINGLE_DH_USE},
    {"OP_SINGLE_ECDH_USE", (int64_t)SSL_OP_SINGLE_ECDH_USE},
    {"OP_NO_COMPRESSION", (int64_t)SSL_OP_NO_COMPRESSION},
    {"OP_NO_TICKET", (int64_t)SSL_OP_NO_TICKET},
    {"OP_NO_RENEGOTIATION", (int64_t)SSL_OP_NO_RENEGOTIATION},
    {"OP_ENABLE_MIDDLEBOX_COMPAT", (int64_t)SSL_OP_ENABLE_MIDDLEBOX_COMPAT},
    {"OP_IGNORE_UNEXPECTED_EOF", (int64_t)SSL_OP_IGNORE_UNEXPECTED_EOF},
    {"OP_LEGACY_SERVER_CONNECT", (int64_t)SSL_OP_LEGACY_SERVER_CONNECT},
#ifdef SSL_OP_ENABLE_KTLS
    {"OP_ENABLE_KTLS", (int64_t)SSL_OP_ENABLE_KTLS},
#endif

    {"VERIFY_DEFAULT", 0},
    {"VERIFY_CRL_CHECK_LEAF", (int64_t)X509_V_FLAG_CRL_CHECK},
    {"VERIFY_CRL_CHECK_CHAIN", (int64_t)(X509_V_FLAG_CRL_CHECK | X509_V_FLAG_CRL_CHECK_ALL)},
    {"VERIFY_X509_STRICT", (int64_t)X509_V_FLAG_X509_STRICT},
    {"VERIFY_X509_TRUSTED_FIRST", (int64_t)X509_V_FLAG_TRUSTED_FIRST},
    {"VERIFY_ALLOW_PROXY_CERTS", (int64_t)X509_V_FLAG_ALLOW_PROXY_CERTS},
    {"VERIFY_X509_PARTIAL_CHAIN", (int64_t)X509_V_FLAG_PARTIAL_CHAIN},

    {"HOSTFLAG_ALWAYS_CHECK_SUBJECT", (int64_t)X509_CHECK_FLAG_ALWAYS_CHECK_SUBJECT},
    {"HOSTFLAG_NEVER_CHECK_SUBJECT", (int64_t)X509_CHECK_FLAG_NEVER_CHECK_SUBJECT},
    {"HOSTFLAG_NO_WILDCARDS", (int64_t)X509_CHECK_FLAG_NO_WILDCARDS},
    {"HOSTFLAG_NO_PARTIAL_WILDCARDS", (int64_t)X509_CHECK_FLAG_NO_PARTIAL_WILDCARDS},
    {"HOSTFLAG_MULTI_LABEL_WILDCARDS", (int64_t)X509_CHECK_FLAG_MULTI_LABEL_WILDCARDS},
    {"HOSTFLAG_SINGLE_LABEL_SUBDOMAINS", (int64_t)X509_CHECK_FLAG_SINGLE_LABEL_SUBDOMAINS},

    {"ENCODING_PEM", 1},
    {"ENCODING_DER", 2},

    {"ALERT_DESCRIPTION_CLOSE_NOTIFY", SSL_AD_CLOSE_NOTIFY},
    {"ALERT_DESCRIPTION_UNEXPECTED_MESSAGE", SSL_AD_UNEXPECTED_MESSAGE},
    {"ALERT_DESCRIPTION_BAD_RECORD_MAC", SSL_AD_BAD_RECORD_MAC},
    {"ALERT_DESCRIPTION_RECORD_OVERFLOW", SSL_AD_RECORD_OVERFLOW},
    {"ALERT_DESCRIPTION_DECOMPRESSION_FAILURE", SSL_AD_DECOMPRESSION_FAILURE},
    {"ALERT_DESCRIPTION_HANDSHAKE_FAILURE", SSL_AD_HANDSHAKE_FAILURE},
    {"ALERT_DESCRIPTION_BAD_CERTIFICATE", SSL_AD_BAD_CERTIFICATE},
    {"ALERT_DESCRIPTION_UNSUPPORTED_CERTIFICATE", SSL_AD_UNSUPPORTED_CERTIFICATE},
    {"ALERT_DESCRIPTION_CERTIFICATE_REVOKED", SSL_AD_CERTIFICATE_REVOKED},
    {"ALERT_DESCRIPTION_CERTIFICATE_EXPIRED", SSL_AD_CERTIFICATE_EXPIRED},
    {"ALERT_DESCRIPTION_CERTIFICATE_UNKNOWN", SSL_AD_CERTIFICATE_UNKNOWN},
    {"ALERT_DESCRIPTION_ILLEGAL_PARAMETER", SSL_AD_ILLEGAL_PARAMETER},
    {"ALERT_DESCRIPTION_UNKNOWN_CA", SSL_AD_UNKNOWN_CA},
    {"ALERT_DESCRIPTION_ACCESS_DENIED", SSL_AD_ACCESS_DENIED},
    {"ALERT_DESCRIPTION_DECODE_ERROR", SSL_AD_DECODE_ERROR},
    {"ALERT_DESCRIPTION_DECRYPT_ERROR", SSL_AD_DECRYPT_ERROR},
    {"ALERT_DESCRIPTION_PROTOCOL_VERSION", SSL_AD_PROTOCOL_VERSION},
    {"ALERT_DESCRIPTION_INSUFFICIENT_SECURITY", SSL_AD_INSUFFICIENT_SECURITY},
    {"ALERT_DESCRIPTION_INTERNAL_ERROR", SSL_AD_INTERNAL_ERROR},
    {"ALERT_DESCRIPTION_USER_CANCELLED", SSL_AD_USER_CANCELLED},
    {"ALERT_DESCRIPTION_NO_RENEGOTIATION", SSL_AD_NO_RENEGOTIATION},
    {"ALERT_DESCRIPTION_UNSUPPORTED_EXTENSION", SSL_AD_UNSUPPORTED_EXTENSION},
    {"ALERT_DESCRIPTION_CERTIFICATE_UNOBTAINABLE", SSL_AD_CERTIFICATE_UNOBTAINABLE},
    {"ALERT_DESCRIPTION_UNRECOGNIZED_NAME", SSL_AD_UNRECOGNIZED_NAME},
    {"ALERT_DESCRIPTION_BAD_CERTIFICATE_STATUS_RESPONSE", SSL_AD_BAD_CERTIFICATE_STATUS_RESPONSE},
    {"ALERT_DESCRIPTION_BAD_CERTIFICATE_HASH_VALUE", SSL_AD_BAD_CERTIFICATE_HASH_VALUE},
    {"ALERT_DESCRIPTION_UNKNOWN_PSK_IDENTITY", SSL_AD_UNKNOWN_PSK_IDENTITY},
};

int32_t bp_ssl_version_str(uint8_t *buf, size_t cap) {
    const char *v = OpenSSL_version(OPENSSL_VERSION);
    size_t n = strlen(v);
    if (n > cap) n = cap;
    if (n > 0 && buf) memcpy(buf, v, n);
    return (int32_t)n;
}

uint64_t bp_ssl_version_number(void) {
    return (uint64_t)OpenSSL_version_num();
}

void bp_ssl_version_info(int64_t *out5, size_t out5_n) {
    if (!out5 || out5_n < 5) return;
    unsigned long v = OpenSSL_version_num();
    out5[0] = (int64_t)((v >> 28) & 0xF);
    out5[1] = (int64_t)((v >> 20) & 0xFF);
    out5[2] = (int64_t)((v >> 12) & 0xFF);
    out5[3] = (int64_t)((v >> 4) & 0xFF);
    out5[4] = (int64_t)(v & 0xF);
}

int32_t bp_ssl_const_count(void) {
    return (int32_t)(sizeof(g_ssl_consts) / sizeof(g_ssl_consts[0]));
}

int32_t bp_ssl_const_at(int32_t idx, uint8_t *nbuf, size_t ncap,
                        int64_t *vout, size_t vout_n) {
    int32_t n = bp_ssl_const_count();
    if (idx < 0 || idx >= n) return -1;
    const char *nm = g_ssl_consts[idx].name;
    size_t len = strlen(nm);
    if (len > ncap) len = ncap;
    if (len > 0 && nbuf) memcpy(nbuf, nm, len);
    if (vout && vout_n >= 1) vout[0] = g_ssl_consts[idx].val;
    return (int32_t)len;
}

int32_t bp_ssl_rand_bytes(uint8_t *dst, size_t len) {
    if (len == 0) return 1;
    size_t pos = 0;
    while (pos < len) {
        size_t rem = len - pos;
        int chunk = (rem > (size_t)INT_MAX) ? INT_MAX : (int)rem;
        if (RAND_bytes(dst + pos, chunk) != 1) return 0;
        pos += (size_t)chunk;
    }
    return 1;
}

int32_t bp_ssl_rand_status(void) {
    return RAND_status() ? 1 : 0;
}

void bp_ssl_rand_add(const uint8_t *buf, size_t len, double entropy) {
    if (len == 0 || !buf) {
        RAND_add("", 0, entropy);
        return;
    }
    int chunk = (len > (size_t)INT_MAX) ? INT_MAX : (int)len;
    RAND_add(buf, chunk, entropy);
}

static int32_t bp_ssl_pack_obj(ASN1_OBJECT *obj, int32_t *out_nid,
                               uint8_t *buf, size_t cap) {
    if (!obj) return -1;
    int nid = OBJ_obj2nid(obj);
    if (out_nid) *out_nid = (int32_t)nid;
    const char *sn = (nid != NID_undef) ? OBJ_nid2sn(nid) : NULL;
    const char *ln = (nid != NID_undef) ? OBJ_nid2ln(nid) : NULL;
    char oid[128];
    OBJ_obj2txt(oid, sizeof(oid), obj, 1);

    bp_sbuf_t sb = {0};
    sbuf_put_cstr(&sb, sn);
    sbuf_put_cstr(&sb, ln);
    sbuf_put_cstr(&sb, oid);
    size_t n = (sb.len < cap) ? sb.len : cap;
    if (n > 0 && buf) memcpy(buf, sb.data, n);
    free(sb.data);
    return (int32_t)n;
}

int32_t bp_ssl_txt2obj(const uint8_t *s, size_t slen, int32_t name,
                       int32_t *out_nid, size_t out_nid_n,
                       uint8_t *buf, size_t cap) {
    (void)out_nid_n;
    char *z = (char *)malloc(slen + 1);
    if (!z) return -1;
    if (slen > 0 && s) memcpy(z, s, slen);
    z[slen] = '\0';
    ASN1_OBJECT *obj = OBJ_txt2obj(z, name ? 0 : 1);
    free(z);
    if (!obj) { ERR_clear_error(); return -1; }
    int32_t r = bp_ssl_pack_obj(obj, out_nid, buf, cap);
    ASN1_OBJECT_free(obj);
    return r;
}

int32_t bp_ssl_nid2obj(int32_t nid, int32_t *out_nid, size_t out_nid_n,
                       uint8_t *buf, size_t cap) {
    (void)out_nid_n;
    if (nid == NID_undef) return -1;
    ASN1_OBJECT *obj = OBJ_nid2obj((int)nid);
    if (!obj) { ERR_clear_error(); return -1; }
    return bp_ssl_pack_obj(obj, out_nid, buf, cap);
}

int32_t bp_ssl_default_verify_paths(uint8_t *buf, size_t cap) {
    bp_sbuf_t sb = {0};
    sbuf_put_cstr(&sb, X509_get_default_cert_file_env());
    sbuf_put_cstr(&sb, X509_get_default_cert_file());
    sbuf_put_cstr(&sb, X509_get_default_cert_dir_env());
    sbuf_put_cstr(&sb, X509_get_default_cert_dir());
    size_t n = (sb.len < cap) ? sb.len : cap;
    if (n > 0 && buf) memcpy(buf, sb.data, n);
    free(sb.data);
    return (int32_t)n;
}

int32_t bp_ssl_decode_cert_file(const uint8_t *path, size_t plen,
                                uint8_t *buf, size_t cap) {
    char *z = (char *)malloc(plen + 1);
    if (!z) return -1;
    if (plen > 0 && path) memcpy(z, path, plen);
    z[plen] = '\0';
    BIO *bio = BIO_new_file(z, "r");
    free(z);
    if (!bio) { ERR_clear_error(); return -2; }
    X509 *cert = PEM_read_bio_X509(bio, NULL, NULL, NULL);
    BIO_free(bio);
    if (!cert) { ERR_clear_error(); return -1; }
    bp_sbuf_t sb = {0};
    sbuf_put_x509(&sb, cert);
    X509_free(cert);
    size_t cpy = (sb.len < cap) ? sb.len : cap;
    if (cpy > 0 && buf) memcpy(buf, sb.data, cpy);
    int32_t total = (sb.len > (size_t)INT32_MAX) ? -1 : (int32_t)sb.len;
    free(sb.data);
    return total;
}

/* ---- Error capture helper ---------------------------------------------- */

static const char *bp_ssl_short_lib(unsigned long e, char *tmp, size_t tcap) {
    switch (ERR_GET_LIB(e)) {
        case ERR_LIB_SSL:    return "SSL";
        case ERR_LIB_PEM:    return "PEM";
        case ERR_LIB_X509:   return "X509";
        case ERR_LIB_ASN1:   return "ASN1";
        case ERR_LIB_EVP:    return "EVP";
        case ERR_LIB_BIO:    return "BIO";
        case ERR_LIB_RSA:    return "RSA";
        case ERR_LIB_EC:     return "EC";
        case ERR_LIB_DH:     return "DH";
        case ERR_LIB_PKCS7:  return "PKCS7";
        case ERR_LIB_PKCS12: return "PKCS12";
        case ERR_LIB_CRYPTO: return "CRYPTO";
        case ERR_LIB_SYS:    return "SYS";
        case ERR_LIB_X509V3: return "X509V3";
        case ERR_LIB_OBJ:    return "OBJ";
        default: break;
    }
    const char *raw = ERR_lib_error_string(e);
    if (!raw) return "SSL";
    size_t len = strlen(raw);
    const char *suf = " routines";
    size_t slen = strlen(suf);
    if (len > slen && strcmp(raw + len - slen, suf) == 0) {
        size_t n = len - slen;
        if (n >= tcap) n = tcap - 1;
        memcpy(tmp, raw, n);
        tmp[n] = '\0';
        return tmp;
    }
    return raw;
}

/* OpenSSL 3.5 changed the text prefix from "sslv3" to "ssl/tls".
 * Python exposes the stable symbolic reason even when the message changes. */
static const char *bp_ssl_v3_alert(int reason) {
#define ALERT(name) case SSL_R_SSLV3_ALERT_##name: return "SSLV3_ALERT_" #name
    switch (reason) {
        ALERT(BAD_CERTIFICATE);
        ALERT(BAD_RECORD_MAC);
        ALERT(CERTIFICATE_EXPIRED);
        ALERT(CERTIFICATE_REVOKED);
        ALERT(CERTIFICATE_UNKNOWN);
        ALERT(DECOMPRESSION_FAILURE);
        ALERT(HANDSHAKE_FAILURE);
        ALERT(ILLEGAL_PARAMETER);
        ALERT(NO_CERTIFICATE);
        ALERT(UNEXPECTED_MESSAGE);
        ALERT(UNSUPPORTED_CERTIFICATE);
        default: return NULL;
    }
#undef ALERT
}

static void bp_ssl_format_err(unsigned long e,
                              char *lib_out, size_t lib_cap,
                              char *reason_out, size_t reason_cap,
                              char *msg_out, size_t msg_cap) {
    if (e == 0) {
        if (lib_out && lib_cap) lib_out[0] = '\0';
        if (reason_out && reason_cap) reason_out[0] = '\0';
        if (msg_out && msg_cap) snprintf(msg_out, msg_cap, "SSL error");
        return;
    }
    char lib_tmp[64];
    const char *lib = bp_ssl_short_lib(e, lib_tmp, sizeof(lib_tmp));
    const char *rsn = ERR_reason_error_string(e);
    if (lib_out && lib_cap) {
        snprintf(lib_out, lib_cap, "%s", lib);
    }
    /* Common library errors have no entry in Python's reason table. */
    if (ERR_GET_REASON(e) == ERR_R_PEM_LIB) {
        if (reason_out && reason_cap) reason_out[0] = 0;
        if (msg_out && msg_cap) {
            snprintf(msg_out, msg_cap, "[%s] %s", lib, rsn ? rsn : "PEM lib");
        }
        return;
    }
    char up_rsn[128];
    size_t ui = 0;
    if (rsn) {
        for (size_t i = 0; rsn[i] && ui + 1 < sizeof(up_rsn); i++) {
            char ch = rsn[i];
            if (ch >= 'a' && ch <= 'z') ch = (char)(ch - 32);
            else if (ch == ' ') ch = '_';
            up_rsn[ui++] = ch;
        }
    }
    up_rsn[ui] = '\0';
    const char *symbol = ERR_GET_LIB(e) == ERR_LIB_SSL
        ? bp_ssl_v3_alert(ERR_GET_REASON(e)) : NULL;
    if (!symbol) symbol = up_rsn;
    if (reason_out && reason_cap) {
        snprintf(reason_out, reason_cap, "%s", symbol);
    }
    if (msg_out && msg_cap) {
        snprintf(msg_out, msg_cap, "[%s: %s] %s",
                 lib,
                 *symbol ? symbol : "UNKNOWN",
                 rsn ? rsn : "unknown error");
    }
}

static void bp_ssl_capture_err(char *lib_out, size_t lib_cap,
                               char *reason_out, size_t reason_cap,
                               char *msg_out, size_t msg_cap) {
    unsigned long e = ERR_peek_last_error();
    ERR_clear_error();
    bp_ssl_format_err(e, lib_out, lib_cap, reason_out, reason_cap,
                      msg_out, msg_cap);
}

static __thread char g_tls_lib[64];
static __thread char g_tls_reason[128];
static __thread char g_tls_msg[256];

int32_t bp_ssl_last_err_pack(uint8_t *buf, size_t cap) {
    bp_sbuf_t sb = {0};
    sbuf_put_cstr(&sb, g_tls_lib[0] ? g_tls_lib : NULL);
    sbuf_put_cstr(&sb, g_tls_reason[0] ? g_tls_reason : NULL);
    sbuf_put_cstr(&sb, g_tls_msg[0] ? g_tls_msg : "SSL error");
    size_t n = (sb.len < cap) ? sb.len : cap;
    if (n > 0 && buf) memcpy(buf, sb.data, n);
    free(sb.data);
    return (int32_t)n;
}

/* ---- SSLContext -------------------------------------------------------- */

static void bp_ssl_ctx_ref(bp_ssl_ctx_t *c) {
    if (!c) return;
    pthread_mutex_lock(&c->mu);
    c->refcnt += 1;
    pthread_mutex_unlock(&c->mu);
}

static pthread_mutex_t g_keylog_mu = PTHREAD_MUTEX_INITIALIZER;

static void bp_ssl_ctx_unref(bp_ssl_ctx_t *c) {
    if (!c) return;
    pthread_mutex_lock(&c->mu);
    c->refcnt -= 1;
    int dead = (c->refcnt <= 0);
    pthread_mutex_unlock(&c->mu);
    if (dead) {
        pthread_mutex_lock(&g_keylog_mu);
        if (c->keylog_fp) {
            fclose(c->keylog_fp);
            c->keylog_fp = NULL;
        }
        pthread_mutex_unlock(&g_keylog_mu);
        if (c->ctx) SSL_CTX_free(c->ctx);
        pthread_mutex_destroy(&c->mu);
        free(c->alpn_protos);
        free(c);
    }
}

static void cb_keylog(const SSL *ssl, const char *line) {
    if (!ssl || !line) return;
    bp_ssl_obj_t *so = (bp_ssl_obj_t *)SSL_get_app_data(ssl);
    if (!so || !so->ctx) return;
    pthread_mutex_lock(&g_keylog_mu);
    FILE *fp = so->ctx->keylog_fp;
    if (fp) {
        fputs(line, fp);
        fputc('\n', fp);
        fflush(fp);
    }
    pthread_mutex_unlock(&g_keylog_mu);
}

static void cb_msg(int write_p, int version, int content_type,
                   const void *buf, size_t len, SSL *ssl, void *arg) {
    (void)arg;
    bp_ssl_obj_t *so = (bp_ssl_obj_t *)SSL_get_app_data(ssl);
    if (!so || !so->ctx || !so->ctx->has_msg_cb) return;
    int msg_type = -1;
    int eff_ver = version;
    if (len > 0 && buf) {
        const unsigned char *b = (const unsigned char *)buf;
        if (content_type == SSL3_RT_HEADER) {
            msg_type = (int)b[0];
            if (len >= 3) {
                eff_ver = ((int)b[1] << 8) | (int)b[2];
            }
        } else if (content_type == SSL3_RT_CHANGE_CIPHER_SPEC) {
            msg_type = 0x0101;
        } else if (content_type == SSL3_RT_ALERT && len >= 2) {
            msg_type = (int)b[1];
        } else {
            msg_type = (int)b[0];
        }
    }
    int nlen = (!buf || len == 0) ? 0
             : ((len > (size_t)INT_MAX) ? INT_MAX : (int)len);
    const char *src = (nlen > 0) ? (const char *)buf : "";
    pthread_mutex_lock(&so->msg_mu);
    if (sbuf_reserve(&so->msg_buf, 20u + (size_t)nlen)) {
        sbuf_put_i32(&so->msg_buf, write_p ? 1 : 0);
        sbuf_put_i32(&so->msg_buf, (int32_t)eff_ver);
        sbuf_put_i32(&so->msg_buf, (int32_t)content_type);
        sbuf_put_i32(&so->msg_buf, (int32_t)msg_type);
        sbuf_put_strn(&so->msg_buf, src, nlen);
        so->msg_count++;
    }
    pthread_mutex_unlock(&so->msg_mu);
}

static int cb_alpn_select(SSL *ssl, const unsigned char **out,
                          unsigned char *outlen, const unsigned char *in,
                          unsigned int inlen, void *arg) {
    bp_ssl_obj_t *so = (bp_ssl_obj_t *)SSL_get_app_data(ssl);
    bp_ssl_ctx_t *c = (so && so->ctx) ? so->ctx : (bp_ssl_ctx_t *)arg;
    if (!c) return SSL_TLSEXT_ERR_NOACK;
    pthread_mutex_lock(&c->mu);
    if (!c->alpn_protos || c->alpn_len == 0) {
        pthread_mutex_unlock(&c->mu);
        return SSL_TLSEXT_ERR_NOACK;
    }
    int r = SSL_select_next_proto((unsigned char **)out, outlen,
        c->alpn_protos, (unsigned int)c->alpn_len, in, inlen);
    pthread_mutex_unlock(&c->mu);
    if (r == OPENSSL_NPN_NEGOTIATED) {
        return SSL_TLSEXT_ERR_OK;
    }
    return SSL_TLSEXT_ERR_NOACK;
}

static int cb_servername(SSL *ssl, int *al, void *arg) {
    (void)arg;
    bp_ssl_obj_t *so = (bp_ssl_obj_t *)SSL_get_app_data(ssl);
    if (!so) return SSL_TLSEXT_ERR_OK;
    pthread_mutex_lock(&so->mu);
    if (!so->ctx || !so->ctx->has_sni_cb || !so->worker_active) {
        pthread_mutex_unlock(&so->mu);
        return SSL_TLSEXT_ERR_OK;
    }
    const char *sn = SSL_get_servername(ssl, TLSEXT_NAMETYPE_host_name);
    if (sn) {
        snprintf(so->sni_name, sizeof(so->sni_name), "%s", sn);
        so->sni_has_name = 1;
    } else {
        so->sni_name[0] = '\0';
        so->sni_has_name = 0;
    }
    so->hs_ev = BSSL_EV_SNI;
    so->hs_state = 2; /* ev_ready */
    pthread_cond_signal(&so->cv_to_blood);
    while (so->hs_state == 2) {
        pthread_cond_wait(&so->cv_to_c, &so->mu);
    }
    int32_t alert = so->sni_reply_alert;
    int32_t abort = so->sni_abort;
    so->hs_state = 1;
    pthread_mutex_unlock(&so->mu);

    if (abort == 1) {
        *al = SSL_AD_INTERNAL_ERROR;
        return SSL_TLSEXT_ERR_ALERT_FATAL;
    }
    if (abort == 2) {
        *al = SSL_AD_HANDSHAKE_FAILURE;
        return SSL_TLSEXT_ERR_ALERT_FATAL;
    }
    if (alert >= 0) {
        *al = (int)alert;
        return SSL_TLSEXT_ERR_ALERT_FATAL;
    }
    return SSL_TLSEXT_ERR_OK;
}

static pthread_once_t g_ssl_sigpipe_once = PTHREAD_ONCE_INIT;
static _Atomic uint64_t g_next_ctx_id = 1;
static void bp_ssl_ignore_sigpipe(void) {
    signal(SIGPIPE, SIG_IGN);
}

/* Inspect each verified certificate, including intermediates. Hash the
 * entire DER SubjectPublicKeyInfo so cross-signs share the same policy. */
static int bp_ssl_verify_chain(int ok, X509_STORE_CTX *store) {
    if (!ok) return 0;
    X509 *cert = X509_STORE_CTX_get_current_cert(store);
    if (!cert) return 1;

    X509_PUBKEY *spki = X509_get_X509_PUBKEY(cert);
    unsigned char digest[EVP_MAX_MD_SIZE];
    unsigned int len = 0;
    if (!spki ||
        !ASN1_item_digest(ASN1_ITEM_rptr(X509_PUBKEY), EVP_sha256(),
                          spki, digest, &len) ||
        len != sizeof(_distrusted_spki[0])) {
        X509_STORE_CTX_set_error(store, X509_V_ERR_UNSPECIFIED);
        return 0;
    }

    size_t count = sizeof(_distrusted_spki) / sizeof(_distrusted_spki[0]);
    for (size_t i = 0; i < count; ++i) {
        if (memcmp(digest, _distrusted_spki[i], len) == 0) {
            X509_STORE_CTX_set_error(store, X509_V_ERR_CERT_REJECTED);
            return 0;
        }
    }
    return 1;
}

uint64_t bp_ssl_ctx_new(int32_t protocol) {
    pthread_once(&g_ssl_sigpipe_once, bp_ssl_ignore_sigpipe);
    const SSL_METHOD *meth = NULL;
    switch (protocol) {
        case PY_PROTO_TLS_CLIENT: meth = TLS_client_method(); break;
        case PY_PROTO_TLS_SERVER: meth = TLS_server_method(); break;
        case PY_PROTO_TLS_GENERIC:
        case PY_PROTO_TLSv1:
        case PY_PROTO_TLSv1_1:
        case PY_PROTO_TLSv1_2:
            meth = TLS_method(); break;
        default: return 0;
    }
    SSL_CTX *ctx = SSL_CTX_new(meth);
    if (!ctx) return 0;

    bp_ssl_ctx_t *wrap = (bp_ssl_ctx_t *)calloc(1, sizeof(bp_ssl_ctx_t));
    if (!wrap) { SSL_CTX_free(ctx); return 0; }
    wrap->ctx = ctx;
    wrap->id = atomic_fetch_add_explicit(&g_next_ctx_id, 1, memory_order_relaxed);
    pthread_mutex_init(&wrap->mu, NULL);
    wrap->refcnt = 1;
    wrap->protocol = (int)protocol;
    wrap->host_flags = X509_CHECK_FLAG_NO_PARTIAL_WILDCARDS;

    uint64_t opts = (uint64_t)SSL_OP_ALL | (uint64_t)SSL_OP_NO_SSLv2 |
                    (uint64_t)SSL_OP_NO_SSLv3 | (uint64_t)SSL_OP_NO_COMPRESSION |
                    (uint64_t)SSL_OP_CIPHER_SERVER_PREFERENCE |
                    (uint64_t)SSL_OP_SINGLE_DH_USE | (uint64_t)SSL_OP_SINGLE_ECDH_USE;
    SSL_CTX_set_options(ctx, opts);
    X509_VERIFY_PARAM *vparam = SSL_CTX_get0_param(ctx);
    if (vparam) {
        X509_VERIFY_PARAM_set_flags(vparam, X509_V_FLAG_TRUSTED_FIRST);
    }
    /* No SSL_MODE_ENABLE_PARTIAL_WRITE: a single SSL_write must loop
       internally over TLS records, matching CPython _ssl.c. */
    SSL_CTX_set_mode(ctx, SSL_MODE_AUTO_RETRY | SSL_MODE_RELEASE_BUFFERS);
    SSL_CTX_set_session_id_context(ctx, (const unsigned char *)"bpython", 7);

    if (protocol == PY_PROTO_TLS_CLIENT) {
        wrap->verify_mode = 2; /* CERT_REQUIRED */
        wrap->check_hostname = 1;
        SSL_CTX_set_verify(ctx, SSL_VERIFY_PEER, bp_ssl_verify_chain);
    } else {
        wrap->verify_mode = 0; /* CERT_NONE */
        wrap->check_hostname = 0;
        SSL_CTX_set_verify(ctx, SSL_VERIFY_NONE, bp_ssl_verify_chain);
    }
    if (protocol == PY_PROTO_TLSv1) {
        SSL_CTX_set_min_proto_version(ctx, TLS1_VERSION);
        SSL_CTX_set_max_proto_version(ctx, TLS1_VERSION);
    } else if (protocol == PY_PROTO_TLSv1_1) {
        SSL_CTX_set_min_proto_version(ctx, TLS1_1_VERSION);
        SSL_CTX_set_max_proto_version(ctx, TLS1_1_VERSION);
    } else if (protocol == PY_PROTO_TLSv1_2) {
        SSL_CTX_set_min_proto_version(ctx, TLS1_2_VERSION);
        SSL_CTX_set_max_proto_version(ctx, TLS1_2_VERSION);
    }

    SSL_CTX_set_tlsext_servername_callback(ctx, cb_servername);
    SSL_CTX_set_tlsext_servername_arg(ctx, wrap);
    return (uint64_t)(uintptr_t)wrap;
}

void bp_ssl_ctx_free(uint64_t ch) {
    if (!ch) return;
    bp_ssl_ctx_unref((bp_ssl_ctx_t *)(uintptr_t)ch);
}

static void bp_ssl_ctx_apply_verify(bp_ssl_ctx_t *c) {
    int vm = SSL_VERIFY_NONE;
    if (c->verify_mode == 1) vm = SSL_VERIFY_PEER;
    else if (c->verify_mode == 2) vm = SSL_VERIFY_PEER | SSL_VERIFY_FAIL_IF_NO_PEER_CERT;
#ifdef SSL_VERIFY_POST_HANDSHAKE
    if (c->post_handshake_auth && vm != SSL_VERIFY_NONE) {
        vm |= SSL_VERIFY_POST_HANDSHAKE;
    }
#endif
    SSL_CTX_set_verify(c->ctx, vm, bp_ssl_verify_chain);
}

int32_t bp_ssl_ctx_set_verify_mode(uint64_t ch, int32_t mode) {
    bp_ssl_ctx_t *c = (bp_ssl_ctx_t *)(uintptr_t)ch;
    c->verify_mode = mode;
    bp_ssl_ctx_apply_verify(c);
    return 1;
}

void bp_ssl_ctx_set_pha(uint64_t ch, int32_t on) {
    bp_ssl_ctx_t *c = (bp_ssl_ctx_t *)(uintptr_t)ch;
    c->post_handshake_auth = on ? 1 : 0;
#ifdef SSL_VERIFY_POST_HANDSHAKE
    SSL_CTX_set_post_handshake_auth(c->ctx, c->post_handshake_auth);
#endif
    bp_ssl_ctx_apply_verify(c);
}

int32_t bp_ssl_ctx_set_keylog(uint64_t ch, int32_t has_path,
                              const uint8_t *path, size_t plen,
                              int32_t *out_errno, size_t ecap) {
    bp_ssl_ctx_t *c = (bp_ssl_ctx_t *)(uintptr_t)ch;
    if (!has_path) {
        pthread_mutex_lock(&g_keylog_mu);
        SSL_CTX_set_keylog_callback(c->ctx, NULL);
        if (c->keylog_fp) {
            fclose(c->keylog_fp);
            c->keylog_fp = NULL;
        }
        pthread_mutex_unlock(&g_keylog_mu);
        return 0;
    }
    char *z = (char *)malloc(plen + 1);
    if (!z) {
        if (out_errno && ecap >= 1) out_errno[0] = ENOMEM;
        return -1;
    }
    if (plen > 0 && path) memcpy(z, path, plen);
    z[plen] = '\0';
    errno = 0;
    int kfd = open(z, O_WRONLY | O_APPEND | O_CREAT | O_CLOEXEC, 0666);
    int saved_eno = errno;
    free(z);
    if (kfd < 0) {
        if (out_errno && ecap >= 1) out_errno[0] = saved_eno ? saved_eno : EIO;
        return -1;
    }
    errno = 0;
    FILE *fp = fdopen(kfd, "a");
    if (!fp) {
        saved_eno = errno;
        close(kfd);
        if (out_errno && ecap >= 1) out_errno[0] = saved_eno ? saved_eno : EIO;
        return -1;
    }
    pthread_mutex_lock(&g_keylog_mu);
    if (fseek(fp, 0, SEEK_END) == 0 && ftell(fp) == 0) {
        fputs("# TLS secrets log file, generated by OpenSSL / Python\n", fp);
        fflush(fp);
    }
    if (c->keylog_fp) fclose(c->keylog_fp);
    c->keylog_fp = fp;
    SSL_CTX_set_keylog_callback(c->ctx, cb_keylog);
    pthread_mutex_unlock(&g_keylog_mu);
    return 0;
}

void bp_ssl_ctx_set_msg_cb_flag(uint64_t ch, int32_t has) {
    bp_ssl_ctx_t *c = (bp_ssl_ctx_t *)(uintptr_t)ch;
    c->has_msg_cb = has ? 1 : 0;
    SSL_CTX_set_msg_callback(c->ctx, has ? cb_msg : NULL);
}

void bp_ssl_ctx_session_stats(uint64_t ch, int64_t *out11, size_t n) {
    if (!out11 || n < 11) return;
    bp_ssl_ctx_t *c = (bp_ssl_ctx_t *)(uintptr_t)ch;
    out11[0]  = (int64_t)SSL_CTX_sess_number(c->ctx);
    out11[1]  = (int64_t)SSL_CTX_sess_connect(c->ctx);
    out11[2]  = (int64_t)SSL_CTX_sess_connect_good(c->ctx);
    out11[3]  = (int64_t)SSL_CTX_sess_connect_renegotiate(c->ctx);
    out11[4]  = (int64_t)SSL_CTX_sess_accept(c->ctx);
    out11[5]  = (int64_t)SSL_CTX_sess_accept_good(c->ctx);
    out11[6]  = (int64_t)SSL_CTX_sess_accept_renegotiate(c->ctx);
    out11[7]  = (int64_t)SSL_CTX_sess_hits(c->ctx);
    out11[8]  = (int64_t)SSL_CTX_sess_misses(c->ctx);
    out11[9]  = (int64_t)SSL_CTX_sess_timeouts(c->ctx);
    out11[10] = (int64_t)SSL_CTX_sess_cache_full(c->ctx);
}

int32_t bp_ssl_ctx_get_verify_mode(uint64_t ch) {
    bp_ssl_ctx_t *c = (bp_ssl_ctx_t *)(uintptr_t)ch;
    return c->verify_mode;
}

void bp_ssl_ctx_set_check_hostname(uint64_t ch, int32_t on) {
    bp_ssl_ctx_t *c = (bp_ssl_ctx_t *)(uintptr_t)ch;
    c->check_hostname = on ? 1 : 0;
}

int32_t bp_ssl_ctx_get_check_hostname(uint64_t ch) {
    bp_ssl_ctx_t *c = (bp_ssl_ctx_t *)(uintptr_t)ch;
    return c->check_hostname;
}

uint64_t bp_ssl_ctx_get_options(uint64_t ch) {
    bp_ssl_ctx_t *c = (bp_ssl_ctx_t *)(uintptr_t)ch;
    return (uint64_t)SSL_CTX_get_options(c->ctx);
}

int32_t bp_ssl_ctx_set_options(uint64_t ch, uint64_t opts) {
    bp_ssl_ctx_t *c = (bp_ssl_ctx_t *)(uintptr_t)ch;
    uint64_t cur = (uint64_t)SSL_CTX_get_options(c->ctx);
    uint64_t to_clear = cur & ~opts;
    uint64_t to_set = opts & ~cur;
    if (to_clear) SSL_CTX_clear_options(c->ctx, to_clear);
    if (to_set) SSL_CTX_set_options(c->ctx, to_set);
    uint64_t dep_mask = (uint64_t)SSL_OP_NO_SSLv2 | (uint64_t)SSL_OP_NO_SSLv3 |
                        (uint64_t)SSL_OP_NO_TLSv1 | (uint64_t)SSL_OP_NO_TLSv1_1 |
                        (uint64_t)SSL_OP_NO_TLSv1_2 | (uint64_t)SSL_OP_NO_TLSv1_3;
    return (to_set & dep_mask) ? 1 : 0;
}

int64_t bp_ssl_ctx_get_min_version(uint64_t ch) {
    bp_ssl_ctx_t *c = (bp_ssl_ctx_t *)(uintptr_t)ch;
    long v = SSL_CTX_get_min_proto_version(c->ctx);
    return (v == 0) ? -2 : (int64_t)v;
}

int32_t bp_ssl_ctx_set_min_version(uint64_t ch, int64_t ver) {
    bp_ssl_ctx_t *c = (bp_ssl_ctx_t *)(uintptr_t)ch;
    long v = (ver == -2) ? 0 : (ver == -1 ? TLS1_3_VERSION : (long)ver);
    return SSL_CTX_set_min_proto_version(c->ctx, v) ? 1 : 0;
}

int64_t bp_ssl_ctx_get_max_version(uint64_t ch) {
    bp_ssl_ctx_t *c = (bp_ssl_ctx_t *)(uintptr_t)ch;
    long v = SSL_CTX_get_max_proto_version(c->ctx);
    return (v == 0) ? -1 : (int64_t)v;
}

int32_t bp_ssl_ctx_set_max_version(uint64_t ch, int64_t ver) {
    bp_ssl_ctx_t *c = (bp_ssl_ctx_t *)(uintptr_t)ch;
    long v = (ver == -1) ? 0 : (ver == -2 ? SSL3_VERSION : (long)ver);
    return SSL_CTX_set_max_proto_version(c->ctx, v) ? 1 : 0;
}

uint64_t bp_ssl_ctx_get_verify_flags(uint64_t ch) {
    bp_ssl_ctx_t *c = (bp_ssl_ctx_t *)(uintptr_t)ch;
    X509_VERIFY_PARAM *p = SSL_CTX_get0_param(c->ctx);
    return (uint64_t)X509_VERIFY_PARAM_get_flags(p);
}

void bp_ssl_ctx_set_verify_flags(uint64_t ch, uint64_t flags) {
    bp_ssl_ctx_t *c = (bp_ssl_ctx_t *)(uintptr_t)ch;
    X509_VERIFY_PARAM *p = SSL_CTX_get0_param(c->ctx);
    unsigned long cur = X509_VERIFY_PARAM_get_flags(p);
    X509_VERIFY_PARAM_clear_flags(p, cur);
    X509_VERIFY_PARAM_set_flags(p, (unsigned long)flags);
}

uint64_t bp_ssl_ctx_get_host_flags(uint64_t ch) {
    bp_ssl_ctx_t *c = (bp_ssl_ctx_t *)(uintptr_t)ch;
    return (uint64_t)c->host_flags;
}

void bp_ssl_ctx_set_host_flags(uint64_t ch, uint64_t flags) {
    bp_ssl_ctx_t *c = (bp_ssl_ctx_t *)(uintptr_t)ch;
    c->host_flags = (unsigned int)flags;
}

int32_t bp_ssl_ctx_get_security_level(uint64_t ch) {
    bp_ssl_ctx_t *c = (bp_ssl_ctx_t *)(uintptr_t)ch;
    return (int32_t)SSL_CTX_get_security_level(c->ctx);
}

int32_t bp_ssl_ctx_get_num_tickets(uint64_t ch) {
    bp_ssl_ctx_t *c = (bp_ssl_ctx_t *)(uintptr_t)ch;
    return (int32_t)SSL_CTX_get_num_tickets(c->ctx);
}

int32_t bp_ssl_ctx_set_num_tickets(uint64_t ch, int32_t n) {
    bp_ssl_ctx_t *c = (bp_ssl_ctx_t *)(uintptr_t)ch;
    return SSL_CTX_set_num_tickets(c->ctx, (size_t)n) ? 1 : 0;
}

void bp_ssl_ctx_set_sni_flag(uint64_t ch, int32_t has) {
    bp_ssl_ctx_t *c = (bp_ssl_ctx_t *)(uintptr_t)ch;
    c->has_sni_cb = has ? 1 : 0;
}

int32_t bp_ssl_ctx_set_ciphers(uint64_t ch, const uint8_t *s, size_t len) {
    bp_ssl_ctx_t *c = (bp_ssl_ctx_t *)(uintptr_t)ch;
    char *z = (char *)malloc(len + 1);
    if (!z) return 0;
    if (len > 0 && s) memcpy(z, s, len);
    z[len] = '\0';
    int r = SSL_CTX_set_cipher_list(c->ctx, z);
    free(z);
    if (!r) {
        bp_ssl_capture_err(g_tls_lib, sizeof(g_tls_lib),
            g_tls_reason, sizeof(g_tls_reason), g_tls_msg, sizeof(g_tls_msg));
        return 0;
    }
    return 1;
}

/* Returns 0 on success, -1 on unknown curve (ValueError), -2 on SSL error. */
int32_t bp_ssl_ctx_set_ecdh_curve(uint64_t ch, const uint8_t *name,
    size_t len) {
    bp_ssl_ctx_t *c = (bp_ssl_ctx_t *)(uintptr_t)ch;
    if (!c || !name || len == 0) return -1;
    for (size_t i = 0; i < len; i++) {
        if (name[i] == 0) return -1;
    }
    char *z = (char *)malloc(len + 1);
    if (!z) {
        g_tls_lib[0] = '\0';
        g_tls_reason[0] = '\0';
        snprintf(g_tls_msg, sizeof(g_tls_msg), "out of memory");
        return -2;
    }
    memcpy(z, name, len);
    z[len] = '\0';
    int nid = OBJ_sn2nid(z);
    if (nid == NID_undef) { nid = OBJ_ln2nid(z); }
    free(z);
    if (nid == NID_undef) return -1;
    ERR_clear_error();
    pthread_mutex_lock(&c->mu);
    int ok = (int)SSL_CTX_set1_curves(c->ctx, &nid, 1);
    pthread_mutex_unlock(&c->mu);
    if (ok != 1) {
        if (ERR_peek_error() == 0) {
            return -1;
        }
        bp_ssl_capture_err(g_tls_lib, sizeof(g_tls_lib),
            g_tls_reason, sizeof(g_tls_reason), g_tls_msg, sizeof(g_tls_msg));
        return -2;
    }
    return 0;
}

/* Returns 0 on success, -1 on OS open error (out_errno[0] set), -2 on SSL error. */
int32_t bp_ssl_ctx_load_dh_params(uint64_t ch, const uint8_t *path,
    size_t plen, int32_t *out_errno, size_t ecap) {
    bp_ssl_ctx_t *c = (bp_ssl_ctx_t *)(uintptr_t)ch;
    if (!c || !path || plen == 0) {
        if (out_errno && ecap >= 1) out_errno[0] = ENOENT;
        return -1;
    }
    if (memchr(path, 0, plen) != NULL) {
        if (out_errno && ecap >= 1) out_errno[0] = EINVAL;
        return -1;
    }
    char *z = (char *)malloc(plen + 1);
    if (!z) {
        if (out_errno && ecap >= 1) out_errno[0] = ENOMEM;
        return -1;
    }
    memcpy(z, path, plen);
    z[plen] = '\0';
    FILE *fp = fopen(z, "rb");
    if (!fp) {
        int eno = errno;
        free(z);
        if (out_errno && ecap >= 1) out_errno[0] = eno;
        return -1;
    }
    free(z);
    ERR_clear_error();
#if OPENSSL_VERSION_NUMBER >= 0x30000000L
    BIO *bio = BIO_new_fp(fp, BIO_CLOSE);
    if (!bio) {
        fclose(fp);
        bp_ssl_capture_err(g_tls_lib, sizeof(g_tls_lib),
            g_tls_reason, sizeof(g_tls_reason), g_tls_msg, sizeof(g_tls_msg));
        return -2;
    }
    EVP_PKEY *dh = PEM_read_bio_Parameters(bio, NULL);
    BIO_free(bio);
    if (!dh) {
        /* Prefer PEM error from the queue (matching CPython's PEM_read_DHparams). */
        unsigned long pem_err = 0;
        unsigned long e;
        while ((e = ERR_get_error()) != 0) {
            if (ERR_GET_LIB(e) == ERR_LIB_PEM) {
                pem_err = e;
            }
        }
        if (pem_err != 0) {
            bp_ssl_format_err(pem_err, g_tls_lib, sizeof(g_tls_lib),
                g_tls_reason, sizeof(g_tls_reason),
                g_tls_msg, sizeof(g_tls_msg));
        } else {
            snprintf(g_tls_lib, sizeof(g_tls_lib), "PEM");
            snprintf(g_tls_reason, sizeof(g_tls_reason), "NO_START_LINE");
            snprintf(g_tls_msg, sizeof(g_tls_msg),
                     "[PEM: NO_START_LINE] no start line");
        }
        return -2;
    }
    pthread_mutex_lock(&c->mu);
    int ok = SSL_CTX_set0_tmp_dh_pkey(c->ctx, dh);
    pthread_mutex_unlock(&c->mu);
    if (ok != 1) {
        EVP_PKEY_free(dh);
        bp_ssl_capture_err(g_tls_lib, sizeof(g_tls_lib),
            g_tls_reason, sizeof(g_tls_reason), g_tls_msg, sizeof(g_tls_msg));
        return -2;
    }
#else
    DH *dh = PEM_read_DHparams(fp, NULL, NULL, NULL);
    fclose(fp);
    if (!dh) {
        bp_ssl_capture_err(g_tls_lib, sizeof(g_tls_lib),
            g_tls_reason, sizeof(g_tls_reason), g_tls_msg, sizeof(g_tls_msg));
        return -2;
    }
    pthread_mutex_lock(&c->mu);
    int ok = (int)SSL_CTX_set_tmp_dh(c->ctx, dh);
    pthread_mutex_unlock(&c->mu);
    DH_free(dh);
    if (ok != 1) {
        bp_ssl_capture_err(g_tls_lib, sizeof(g_tls_lib),
            g_tls_reason, sizeof(g_tls_reason), g_tls_msg, sizeof(g_tls_msg));
        return -2;
    }
#endif
    return 0;
}

int32_t bp_ssl_ctx_get_ciphers(uint64_t ch, uint8_t *buf, size_t cap) {
    bp_ssl_ctx_t *c = (bp_ssl_ctx_t *)(uintptr_t)ch;
    STACK_OF(SSL_CIPHER) *sk = SSL_CTX_get_ciphers(c->ctx);
    bp_sbuf_t sb = {0};
    int n = sk ? sk_SSL_CIPHER_num(sk) : 0;
    sbuf_put_i32(&sb, (int32_t)n);
    for (int i = 0; i < n; i++) {
        const SSL_CIPHER *ci = sk_SSL_CIPHER_value(sk, i);
        char desc[512];
        desc[0] = '\0';
        if (SSL_CIPHER_description(ci, desc, (int)sizeof(desc))) {
            size_t dl = strlen(desc);
            while (dl > 0 && (desc[dl - 1] == '\n' || desc[dl - 1] == '\r')) {
                desc[--dl] = '\0';
            }
        }
        int alg_bits = 0;
        int strength_bits = SSL_CIPHER_get_bits(ci, &alg_bits);
        int aead = SSL_CIPHER_is_aead(ci) ? 1 : 0;
        int sym_nid = SSL_CIPHER_get_cipher_nid(ci);
        int dig_nid = SSL_CIPHER_get_digest_nid(ci);
        int kx_nid  = SSL_CIPHER_get_kx_nid(ci);
        int au_nid  = SSL_CIPHER_get_auth_nid(ci);
        sbuf_put_cstr(&sb, SSL_CIPHER_get_name(ci));
        sbuf_put_cstr(&sb, SSL_CIPHER_get_version(ci));
        sbuf_put_cstr(&sb, desc);
        sbuf_put_i32(&sb, (int32_t)strength_bits);
        sbuf_put_i32(&sb, (int32_t)alg_bits);
        sbuf_put_i32(&sb, (int32_t)SSL_CIPHER_get_id(ci));
        sbuf_put_i32(&sb, (int32_t)aead);
        sbuf_put_cstr(&sb, sym_nid != NID_undef ? OBJ_nid2ln(sym_nid) : NULL);
        sbuf_put_cstr(&sb, dig_nid != NID_undef ? OBJ_nid2ln(dig_nid) : NULL);
        sbuf_put_cstr(&sb, kx_nid  != NID_undef ? OBJ_nid2ln(kx_nid)  : NULL);
        sbuf_put_cstr(&sb, au_nid  != NID_undef ? OBJ_nid2ln(au_nid)  : NULL);
    }
    size_t cpy = (sb.len < cap) ? sb.len : cap;
    if (cpy > 0 && buf) memcpy(buf, sb.data, cpy);
    int32_t total = (sb.len > (size_t)INT32_MAX) ? -1 : (int32_t)sb.len;
    free(sb.data);
    return total;
}

int32_t bp_ssl_ctx_set_alpn(uint64_t ch, const uint8_t *protos, size_t len) {
    bp_ssl_ctx_t *c = (bp_ssl_ctx_t *)(uintptr_t)ch;
    pthread_mutex_lock(&c->mu);
    if (len > 0 && protos) {
        if (len > (size_t)UINT_MAX) {
            pthread_mutex_unlock(&c->mu);
            return 0;
        }
        uint8_t *copy = (uint8_t *)malloc(len);
        if (!copy) {
            pthread_mutex_unlock(&c->mu);
            return 0;
        }
        memcpy(copy, protos, len);
        if (SSL_CTX_set_alpn_protos(c->ctx, copy, (unsigned int)len) != 0) {
            free(copy);
            pthread_mutex_unlock(&c->mu);
            return 0;
        }
        free(c->alpn_protos);
        c->alpn_protos = copy;
        c->alpn_len = len;
        SSL_CTX_set_alpn_select_cb(c->ctx, cb_alpn_select, c);
    } else {
        SSL_CTX_set_alpn_protos(c->ctx, NULL, 0);
        SSL_CTX_set_alpn_select_cb(c->ctx, NULL, NULL);
        free(c->alpn_protos);
        c->alpn_protos = NULL;
        c->alpn_len = 0;
    }
    pthread_mutex_unlock(&c->mu);
    return 1;
}

typedef struct {
    int has_pw;
    int probe_pw;
    int pw_needed;
    const uint8_t *pw;
    size_t len;
} bp_pw_t;

static int cb_pw_pass(char *buf, int size, int rwflag, void *u) {
    (void)rwflag;
    bp_pw_t *pw = (bp_pw_t *)u;
    if (!pw || size <= 0) return -1;
    if (pw->probe_pw) {
        pw->pw_needed = 1;
        return -1;
    }
    if (!pw->has_pw) return -1;
    if (!pw->pw || pw->len == 0) return 0;
    int n = (pw->len < (size_t)size) ? (int)pw->len : size;
    if (n > 0) memcpy(buf, pw->pw, (size_t)n);
    return n;
}

int32_t bp_ssl_ctx_load_cert_chain(uint64_t ch,
                                   const uint8_t *certf, size_t certf_len,
                                   int32_t has_key, const uint8_t *keyf, size_t keyf_len,
                                   int32_t has_pw, const uint8_t *pw, size_t pw_len,
                                   int32_t *out_errno, size_t out_errno_n) {
    (void)out_errno_n;
    if (out_errno) *out_errno = 0;
    bp_ssl_ctx_t *c = (bp_ssl_ctx_t *)(uintptr_t)ch;
    char *zc = (char *)malloc(certf_len + 1);
    if (!zc) return 0;
    if (certf_len > 0 && certf) memcpy(zc, certf, certf_len);
    zc[certf_len] = '\0';
    char *zk = NULL;
    if (has_key) {
        zk = (char *)malloc(keyf_len + 1);
        if (!zk) { free(zc); return 0; }
        if (keyf_len > 0 && keyf) memcpy(zk, keyf, keyf_len);
        zk[keyf_len] = '\0';
    }

    pthread_mutex_lock(&c->mu);
    /* has_pw == 2 means probe-only (defer calling Python password callback). */
    bp_pw_t pwb = {
        has_pw == 1 ? 1 : 0,
        has_pw == 2 ? 1 : 0,
        0,
        has_pw == 1 ? pw : NULL,
        has_pw == 1 ? pw_len : 0
    };
    SSL_CTX_set_default_passwd_cb(c->ctx, cb_pw_pass);
    SSL_CTX_set_default_passwd_cb_userdata(c->ctx, &pwb);

    errno = 0;
    ERR_clear_error();
    int ok = SSL_CTX_use_certificate_chain_file(c->ctx, zc);
    if (ok == 1) {
        errno = 0;
        ok = SSL_CTX_use_PrivateKey_file(c->ctx, zk ? zk : zc, SSL_FILETYPE_PEM);
    }
    if (ok == 1) {
        ok = SSL_CTX_check_private_key(c->ctx);
    }
    int saved_errno = errno;

    SSL_CTX_set_default_passwd_cb(c->ctx, NULL);
    SSL_CTX_set_default_passwd_cb_userdata(c->ctx, NULL);
    pthread_mutex_unlock(&c->mu);
    free(zc);
    free(zk);

    if (ok != 1) {
        if (pwb.pw_needed) {
            ERR_clear_error();
            return -3;
        }
        unsigned long e = ERR_peek_error();
        if (ERR_GET_LIB(e) == ERR_LIB_SYS && saved_errno != 0) {
            ERR_clear_error();
            if (out_errno) *out_errno = saved_errno;
            return -2;
        }
        bp_ssl_capture_err(g_tls_lib, sizeof(g_tls_lib),
            g_tls_reason, sizeof(g_tls_reason), g_tls_msg, sizeof(g_tls_msg));
        return 0;
    }
    return 1;
}

/* SSLContext.load_verify_locations: trusts the certificates of a file, of a
 * directory, and of `cad`, which is DER or PEM. Returns 1, 0 with the TLS
 * error captured, or -2 with an errno. */
int32_t bp_ssl_ctx_load_verify(uint64_t ch,
                               int32_t has_cafile, const uint8_t *caf, size_t caf_len,
                               int32_t has_capath, const uint8_t *cap, size_t cap_len,
                               int32_t has_cadata, int32_t is_der,
                               const uint8_t *cad, size_t cad_len,
                               int32_t *out_errno, size_t out_errno_n) {
    (void)out_errno_n;
    if (out_errno) *out_errno = 0;
    bp_ssl_ctx_t *c = (bp_ssl_ctx_t *)(uintptr_t)ch;
    ERR_clear_error();

    if (has_cafile || has_capath) {
        char *zf = NULL, *zp = NULL;
        if (has_cafile) {
            zf = (char *)malloc(caf_len + 1);
            if (!zf) return 0;
            if (caf_len > 0 && caf) memcpy(zf, caf, caf_len);
            zf[caf_len] = '\0';
        }
        if (has_capath) {
            zp = (char *)malloc(cap_len + 1);
            if (!zp) { free(zf); return 0; }
            if (cap_len > 0 && cap) memcpy(zp, cap, cap_len);
            zp[cap_len] = '\0';
        }
        errno = 0;
        int ok = SSL_CTX_load_verify_locations(c->ctx, zf, zp);
        int saved_errno = errno;
        free(zf); free(zp);
        if (ok != 1) {
            /* A file that cannot be read is an OSError, not an SSLError. */
            unsigned long e = ERR_peek_error();
            if (ERR_GET_LIB(e) == ERR_LIB_SYS && saved_errno != 0) {
                ERR_clear_error();
                if (out_errno) *out_errno = saved_errno;
                return -2;
            }
            bp_ssl_capture_err(g_tls_lib, sizeof(g_tls_lib),
                g_tls_reason, sizeof(g_tls_reason), g_tls_msg, sizeof(g_tls_msg));
            return 0;
        }
    }

    if (has_cadata) {
        X509_STORE *store = SSL_CTX_get_cert_store(c->ctx);
        int loaded = 0;
        int err_flag = 0;
        if (is_der) {
            if (cad_len > (size_t)INT_MAX) {
                snprintf(g_tls_lib, sizeof(g_tls_lib), "SSL");
                snprintf(g_tls_reason, sizeof(g_tls_reason), "OVERFLOW");
                snprintf(g_tls_msg, sizeof(g_tls_msg), "cadata too large");
                return 0;
            }
            if (cad_len > 0 && cad) {
                BIO *bio = BIO_new_mem_buf(cad, (int)cad_len);
                if (!bio) {
                    bp_ssl_capture_err(g_tls_lib, sizeof(g_tls_lib),
                        g_tls_reason, sizeof(g_tls_reason),
                        g_tls_msg, sizeof(g_tls_msg));
                    return 0;
                }
                /* DER certificates follow each other without a separator. */
                while (BIO_ctrl_pending(bio) > 0) {
                    X509 *x = d2i_X509_bio(bio, NULL);
                    if (!x) { err_flag = 1; break; }
                    int ar = X509_STORE_add_cert(store, x);
                    X509_free(x);
                    if (!ar) {
                        unsigned long ae = ERR_peek_last_error();
                        if (ERR_GET_LIB(ae) == ERR_LIB_X509 &&
                            ERR_GET_REASON(ae) == X509_R_CERT_ALREADY_IN_HASH_TABLE) {
                            ERR_clear_error();
                        } else {
                            err_flag = 1;
                            break;
                        }
                    }
                    loaded++;
                }
                BIO_free(bio);
            }
        } else {
            if (cad_len > (size_t)INT_MAX) {
                snprintf(g_tls_lib, sizeof(g_tls_lib), "SSL");
                snprintf(g_tls_reason, sizeof(g_tls_reason), "OVERFLOW");
                snprintf(g_tls_msg, sizeof(g_tls_msg), "cadata too large");
                return 0;
            }
            if (cad_len > 0 && cad) {
                BIO *bio = BIO_new_mem_buf(cad, (int)cad_len);
                if (!bio) {
                    bp_ssl_capture_err(g_tls_lib, sizeof(g_tls_lib),
                        g_tls_reason, sizeof(g_tls_reason),
                        g_tls_msg, sizeof(g_tls_msg));
                    return 0;
                }
                for (;;) {
                    X509 *x = PEM_read_bio_X509_AUX(bio, NULL, NULL, NULL);
                    if (!x) {
                        /* After the last certificate, no further start line
                         * is the normal end of the data. */
                        unsigned long pe = ERR_peek_last_error();
                        if (ERR_GET_LIB(pe) == ERR_LIB_PEM &&
                            ERR_GET_REASON(pe) == PEM_R_NO_START_LINE) {
                            ERR_clear_error();
                        } else if (loaded == 0 || pe != 0) {
                            err_flag = 1;
                        }
                        break;
                    }
                    int ar = X509_STORE_add_cert(store, x);
                    X509_free(x);
                    if (!ar) {
                        unsigned long ae = ERR_peek_last_error();
                        if (ERR_GET_LIB(ae) == ERR_LIB_X509 &&
                            ERR_GET_REASON(ae) == X509_R_CERT_ALREADY_IN_HASH_TABLE) {
                            ERR_clear_error();
                        } else {
                            err_flag = 1;
                            break;
                        }
                    }
                    loaded++;
                }
                BIO_free(bio);
            }
        }
        if (err_flag || loaded == 0) {
            if (ERR_peek_error() == 0) {
                g_tls_lib[0] = '\0';
                g_tls_reason[0] = '\0';
                snprintf(g_tls_msg, sizeof(g_tls_msg), "%s",
                         is_der
                             ? "not enough data: cadata does not contain a certificate"
                             : "no start line: cadata does not contain a certificate");
            } else {
                unsigned long e = (loaded == 0) ? ERR_peek_error() : ERR_peek_last_error();
                ERR_clear_error();
                bp_ssl_format_err(e, g_tls_lib, sizeof(g_tls_lib),
                    g_tls_reason, sizeof(g_tls_reason), g_tls_msg, sizeof(g_tls_msg));
                if (loaded == 0) {
                    const char *extra = ": cadata does not contain a certificate";
                    size_t cur = strlen(g_tls_msg);
                    if (cur + strlen(extra) + 1 < sizeof(g_tls_msg)) {
                        memcpy(g_tls_msg + cur, extra, strlen(extra) + 1);
                    }
                }
            }
            return 0;
        }
        ERR_clear_error();
    }
    return 1;
}

int32_t bp_ssl_ctx_set_default_verify_paths(uint64_t ch) {
    bp_ssl_ctx_t *c = (bp_ssl_ctx_t *)(uintptr_t)ch;
    return SSL_CTX_set_default_verify_paths(c->ctx) == 1 ? 1 : 0;
}

void bp_ssl_ctx_cert_store_stats(uint64_t ch, int64_t *out3, size_t out3_n) {
    if (!out3 || out3_n < 3) return;
    out3[0] = out3[1] = out3[2] = 0;
    bp_ssl_ctx_t *c = (bp_ssl_ctx_t *)(uintptr_t)ch;
    X509_STORE *store = SSL_CTX_get_cert_store(c->ctx);
    if (!store) return;
    X509_STORE_lock(store);
    STACK_OF(X509_OBJECT) *objs = X509_STORE_get0_objects(store);
    int n = objs ? sk_X509_OBJECT_num(objs) : 0;
    for (int i = 0; i < n; i++) {
        X509_OBJECT *o = sk_X509_OBJECT_value(objs, i);
        int tp = X509_OBJECT_get_type(o);
        if (tp == X509_LU_X509) {
            out3[0]++;
            X509 *x = X509_OBJECT_get0_X509(o);
            if (x && X509_check_ca(x)) out3[1]++;
        } else if (tp == X509_LU_CRL) {
            out3[2]++;
        }
    }
    X509_STORE_unlock(store);
}

int32_t bp_ssl_ctx_get_ca_certs(uint64_t ch, int32_t binary_form,
                                uint8_t *buf, size_t cap) {
    bp_ssl_ctx_t *c = (bp_ssl_ctx_t *)(uintptr_t)ch;
    X509_STORE *store = SSL_CTX_get_cert_store(c->ctx);
    bp_sbuf_t sb = {0};
    if (!store) { sbuf_put_i32(&sb, 0); goto done; }
    X509_STORE_lock(store);
    STACK_OF(X509_OBJECT) *objs = X509_STORE_get0_objects(store);
    int n = objs ? sk_X509_OBJECT_num(objs) : 0;
    int cnt = 0;
    for (int i = 0; i < n; i++) {
        X509_OBJECT *o = sk_X509_OBJECT_value(objs, i);
        if (X509_OBJECT_get_type(o) == X509_LU_X509) {
            X509 *x = X509_OBJECT_get0_X509(o);
            if (x && X509_check_ca(x)) cnt++;
        }
    }
    sbuf_put_i32(&sb, (int32_t)cnt);
    for (int i = 0; i < n; i++) {
        X509_OBJECT *o = sk_X509_OBJECT_value(objs, i);
        if (X509_OBJECT_get_type(o) == X509_LU_X509) {
            X509 *x = X509_OBJECT_get0_X509(o);
            if (!x || !X509_check_ca(x)) continue;
            if (binary_form) {
                unsigned char *der = NULL;
                int dlen = i2d_X509(x, &der);
                sbuf_put_strn(&sb, (const char *)der, dlen);
                if (der) OPENSSL_free(der);
            } else {
                sbuf_put_x509(&sb, x);
            }
        }
    }
    X509_STORE_unlock(store);
done:;
    size_t cpy = (sb.len < cap) ? sb.len : cap;
    if (cpy > 0 && buf) memcpy(buf, sb.data, cpy);
    int32_t total = (sb.len > (size_t)INT32_MAX) ? -1 : (int32_t)sb.len;
    free(sb.data);
    return total;
}

/* ---- MemoryBIO --------------------------------------------------------- */

uint64_t bp_ssl_mbio_new(void) {
    BIO *bio = BIO_new(BIO_s_mem());
    if (!bio) return 0;
    BIO_set_mem_eof_return(bio, -1);
    bp_ssl_mbio_t *m = (bp_ssl_mbio_t *)calloc(1, sizeof(bp_ssl_mbio_t));
    if (!m) { BIO_free(bio); return 0; }
    m->bio = bio;
    return (uint64_t)(uintptr_t)m;
}

void bp_ssl_mbio_free(uint64_t mh) {
    if (!mh) return;
    bp_ssl_mbio_t *m = (bp_ssl_mbio_t *)(uintptr_t)mh;
    if (m->bio) BIO_free(m->bio);
    free(m);
}

int64_t bp_ssl_mbio_pending(uint64_t mh) {
    if (!mh) return 0;
    bp_ssl_mbio_t *m = (bp_ssl_mbio_t *)(uintptr_t)mh;
    return (int64_t)BIO_ctrl_pending(m->bio);
}

int32_t bp_ssl_mbio_eof(uint64_t mh) {
    if (!mh) return 1;
    bp_ssl_mbio_t *m = (bp_ssl_mbio_t *)(uintptr_t)mh;
    return (m->eof_written && BIO_ctrl_pending(m->bio) == 0) ? 1 : 0;
}

int32_t bp_ssl_mbio_write(uint64_t mh, const uint8_t *data, size_t len) {
    if (!mh) return -1;
    bp_ssl_mbio_t *m = (bp_ssl_mbio_t *)(uintptr_t)mh;
    if (m->eof_written) return -2;
    if (len == 0) return 0;
    int chunk = (len > (size_t)INT_MAX) ? INT_MAX : (int)len;
    int r = BIO_write(m->bio, data, chunk);
    return (int32_t)r;
}

int32_t bp_ssl_mbio_read(uint64_t mh, uint8_t *dst, size_t cap) {
    if (!mh || cap == 0) return 0;
    bp_ssl_mbio_t *m = (bp_ssl_mbio_t *)(uintptr_t)mh;
    size_t pend = BIO_ctrl_pending(m->bio);
    if (pend == 0) return 0;
    size_t want = (cap < pend) ? cap : pend;
    if (want > (size_t)INT_MAX) want = (size_t)INT_MAX;
    int r = BIO_read(m->bio, dst, (int)want);
    return (r > 0) ? (int32_t)r : 0;
}

void bp_ssl_mbio_write_eof(uint64_t mh) {
    if (!mh) return;
    bp_ssl_mbio_t *m = (bp_ssl_mbio_t *)(uintptr_t)mh;
    m->eof_written = 1;
    BIO_set_mem_eof_return(m->bio, 0);
}

/* ---- SSLSession -------------------------------------------------------- */

void bp_ssl_sess_free(uint64_t sh) {
    if (!sh) return;
    bp_ssl_sess_t *s = (bp_ssl_sess_t *)(uintptr_t)sh;
    if (s->sess) SSL_SESSION_free(s->sess);
    free(s);
}

int32_t bp_ssl_sess_id(uint64_t sh, uint8_t *buf, size_t cap) {
    if (!sh) return 0;
    bp_ssl_sess_t *s = (bp_ssl_sess_t *)(uintptr_t)sh;
    unsigned int len = 0;
    const unsigned char *p = SSL_SESSION_get_id(s->sess, &len);
    size_t n = ((size_t)len < cap) ? (size_t)len : cap;
    if (n > 0 && p && buf) memcpy(buf, p, n);
    return (int32_t)n;
}

void bp_ssl_sess_info(uint64_t sh, int64_t *out4, size_t out4_n) {
    if (!out4 || out4_n < 4) return;
    out4[0] = out4[1] = out4[2] = out4[3] = 0;
    if (!sh) return;
    bp_ssl_sess_t *s = (bp_ssl_sess_t *)(uintptr_t)sh;
#if OPENSSL_VERSION_NUMBER >= 0x30400000L
    out4[0] = (int64_t)SSL_SESSION_get_time_ex(s->sess);
#else
    out4[0] = (int64_t)SSL_SESSION_get_time(s->sess);
#endif
    out4[1] = (int64_t)SSL_SESSION_get_timeout(s->sess);
    out4[2] = (int64_t)SSL_SESSION_get_ticket_lifetime_hint(s->sess);
    out4[3] = SSL_SESSION_has_ticket(s->sess) ? 1 : 0;
}

/* ---- _SSLSocket / SSLObject -------------------------------------------- */

static int32_t bp_ssl_classify_err(bp_ssl_obj_t *so, int ret) {
    int saved_errno = errno;
    int err = SSL_get_error(so->ssl, ret);
    so->last_verify_code = 0;
    so->last_lib[0] = '\0';
    so->last_reason[0] = '\0';
    so->last_msg[0] = '\0';

    if (err == SSL_ERROR_NONE) return BP_SSL_OK;
    if (err == SSL_ERROR_WANT_READ) return BP_SSL_WANT_READ;
    if (err == SSL_ERROR_WANT_WRITE) return BP_SSL_WANT_WRITE;
    if (err == SSL_ERROR_ZERO_RETURN) return BP_SSL_ZERO_RETURN;

    /* OpenSSL can queue the transport errno under either error class.
       The last queue entry takes precedence over ambient errno. */
    unsigned long e = ERR_peek_last_error();
    if ((err == SSL_ERROR_SYSCALL || err == SSL_ERROR_SSL) &&
        ERR_GET_LIB(e) == ERR_LIB_SYS) {
        so->last_verify_code = ERR_GET_REASON(e);
        ERR_clear_error();
        return BP_SSL_ERR_OS;
    }
    if (err == SSL_ERROR_SYSCALL) {
        if (e == 0) {
            if (ret == 0 || saved_errno == 0) {
                return BP_SSL_EOF;
            }
            so->last_verify_code = (int32_t)saved_errno;
            return BP_SSL_ERR_OS;
        }
        bp_ssl_capture_err(so->last_lib, sizeof(so->last_lib),
            so->last_reason, sizeof(so->last_reason),
            so->last_msg, sizeof(so->last_msg));
        return BP_SSL_SYSCALL;
    }
    /* SSL_ERROR_SSL */
    long vres = SSL_get_verify_result(so->ssl);
#ifdef SSL_R_UNEXPECTED_EOF_WHILE_READING
    if (ERR_GET_LIB(e) == ERR_LIB_SSL &&
        ERR_GET_REASON(e) == SSL_R_UNEXPECTED_EOF_WHILE_READING) {
        ERR_clear_error();
        return BP_SSL_EOF;
    }
#endif
    bp_ssl_capture_err(so->last_lib, sizeof(so->last_lib),
        so->last_reason, sizeof(so->last_reason),
        so->last_msg, sizeof(so->last_msg));
    if (vres != X509_V_OK &&
        (ERR_GET_REASON(e) == SSL_R_CERTIFICATE_VERIFY_FAILED ||
         strstr(so->last_reason, "CERTIFICATE_VERIFY_FAILED") != NULL)) {
        const char *vmsg = X509_verify_cert_error_string(vres);
        so->last_verify_code = (int32_t)vres;
        snprintf(so->last_lib, sizeof(so->last_lib), "SSL");
        snprintf(so->last_reason, sizeof(so->last_reason), "CERTIFICATE_VERIFY_FAILED");
        snprintf(so->last_msg, sizeof(so->last_msg),
                 "[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: %s",
                 vmsg ? vmsg : "verify failed");
        /* TLS 1.3 clients send CertificateVerify and Finished alongside
         * Certificate. Once the server rejects the chain, a fatal alert
         * has gone out and this connection cannot be reused. Drain the
         * buffered tail of that flight so close does not reset the peer
         * before it sees the alert. Never wait for more bytes. */
        if (so->server_side && so->is_socket &&
            SSL_version(so->ssl) == TLS1_3_VERSION) {
            unsigned char discard[1024];
            for (size_t n = 0; n < SSL3_RT_MAX_PACKET_SIZE;
                 n += sizeof(discard)) {
                ssize_t got = recv(so->fd, discard, sizeof(discard),
                                   MSG_DONTWAIT);
                if (got < (ssize_t)sizeof(discard)) break;
            }
        }
        return BP_SSL_ERR_CERT;
    }
    return BP_SSL_ERR_SSL;
}

void bp_ssl_obj_free(uint64_t soh);

static uint64_t bp_ssl_obj_create(bp_ssl_ctx_t *c, int server_side,
                                  int has_host, const uint8_t *host, size_t hlen,
                                  uint64_t sess_h) {
    /* Enforce PROTOCOL_TLS_CLIENT / PROTOCOL_TLS_SERVER side checks */
    if (c->protocol == PY_PROTO_TLS_CLIENT && server_side) {
        snprintf(g_tls_lib, sizeof(g_tls_lib), "SSL");
        snprintf(g_tls_reason, sizeof(g_tls_reason), "WRONG_SIDE");
        snprintf(g_tls_msg, sizeof(g_tls_msg),
                 "Cannot create a server socket with a PROTOCOL_TLS_CLIENT context");
        return 0;
    }
    if (c->protocol == PY_PROTO_TLS_SERVER && !server_side) {
        snprintf(g_tls_lib, sizeof(g_tls_lib), "SSL");
        snprintf(g_tls_reason, sizeof(g_tls_reason), "WRONG_SIDE");
        snprintf(g_tls_msg, sizeof(g_tls_msg),
                 "Cannot create a client socket with a PROTOCOL_TLS_SERVER context");
        return 0;
    }
    SSL *ssl = SSL_new(c->ctx);
    if (!ssl) return 0;
    bp_ssl_obj_t *so = (bp_ssl_obj_t *)calloc(1, sizeof(bp_ssl_obj_t));
    if (!so) { SSL_free(ssl); return 0; }
    so->ssl = ssl;
    bp_ssl_ctx_ref(c);
    so->ctx = c;
    so->server_side = server_side ? 1 : 0;
    so->fd = -1;
    pthread_mutex_init(&so->mu, NULL);
    pthread_mutex_init(&so->msg_mu, NULL);
    pthread_cond_init(&so->cv_to_blood, NULL);
    pthread_cond_init(&so->cv_to_c, NULL);
    SSL_set_app_data(ssl, so);

    if (server_side) {
        SSL_set_accept_state(ssl);
    } else {
        SSL_set_connect_state(ssl);
#ifdef SSL_VERIFY_POST_HANDSHAKE
        if (c->post_handshake_auth) {
            SSL_set_post_handshake_auth(ssl, 1);
        }
#endif
        if (has_host && host && hlen > 0) {
            if (memchr(host, '\0', hlen) != NULL) {
                bp_ssl_obj_free((uint64_t)(uintptr_t)so);
                return 0;
            }
            char *zh = (char *)malloc(hlen + 1);
            if (!zh) {
                bp_ssl_obj_free((uint64_t)(uintptr_t)so);
                return 0;
            }
            memcpy(zh, host, hlen);
            zh[hlen] = '\0';
            SSL_set_tlsext_host_name(ssl, zh);
            if (c->check_hostname) {
                X509_VERIFY_PARAM *vp = SSL_get0_param(ssl);
                X509_VERIFY_PARAM_set_hostflags(vp, c->host_flags);
                if (X509_VERIFY_PARAM_set1_ip_asc(vp, zh) != 1) {
                    if (X509_VERIFY_PARAM_set1_host(vp, zh, hlen) != 1) {
                        free(zh);
                        bp_ssl_obj_free((uint64_t)(uintptr_t)so);
                        return 0;
                    }
                }
            }
            free(zh);
        }
        if (sess_h) {
            bp_ssl_sess_t *s = (bp_ssl_sess_t *)(uintptr_t)sess_h;
            if (s->sess) {
                SSL_SESSION *dup = SSL_SESSION_dup(s->sess);
                if (dup) {
                    SSL_set_session(ssl, dup);
                    SSL_SESSION_free(dup);
                } else {
                    ERR_clear_error();
                    SSL_set_session(ssl, s->sess);
                }
            }
        }
    }
    return (uint64_t)(uintptr_t)so;
}

uint64_t bp_ssl_wrap_bio(uint64_t ch, uint64_t in_mh, uint64_t out_mh,
                         int32_t server_side, int32_t has_host,
                         const uint8_t *host, size_t hlen, uint64_t sess_h) {
    bp_ssl_ctx_t *c = (bp_ssl_ctx_t *)(uintptr_t)ch;
    bp_ssl_mbio_t *in_m = (bp_ssl_mbio_t *)(uintptr_t)in_mh;
    bp_ssl_mbio_t *out_m = (bp_ssl_mbio_t *)(uintptr_t)out_mh;
    uint64_t sh = bp_ssl_obj_create(c, server_side, has_host, host, hlen, sess_h);
    if (!sh) return 0;
    bp_ssl_obj_t *so = (bp_ssl_obj_t *)(uintptr_t)sh;
    so->is_socket = 0;
    BIO_up_ref(in_m->bio);
    BIO_up_ref(out_m->bio);
    SSL_set0_rbio(so->ssl, in_m->bio);
    SSL_set0_wbio(so->ssl, out_m->bio);
    return sh;
}

uint64_t bp_ssl_wrap_socket(uint64_t ch, int32_t fd, int32_t server_side,
                            int32_t has_host, const uint8_t *host, size_t hlen,
                            uint64_t sess_h) {
    bp_ssl_ctx_t *c = (bp_ssl_ctx_t *)(uintptr_t)ch;
    uint64_t sh = bp_ssl_obj_create(c, server_side, has_host, host, hlen, sess_h);
    if (!sh) return 0;
    bp_ssl_obj_t *so = (bp_ssl_obj_t *)(uintptr_t)sh;
    so->is_socket = 1;
    so->fd = (int)fd;
    if (SSL_set_fd(so->ssl, (int)fd) != 1) {
        bp_ssl_obj_free(sh);
        return 0;
    }
    return sh;
}

void bp_ssl_obj_free(uint64_t soh) {
    if (!soh) return;
    bp_ssl_obj_t *so = (bp_ssl_obj_t *)(uintptr_t)soh;
    pthread_mutex_lock(&so->mu);
    int active = so->worker_active;
    if (active) {
        so->sni_abort = 1;
        so->hs_state = 3;
        pthread_cond_signal(&so->cv_to_c);
    }
    pthread_mutex_unlock(&so->mu);
    if (active) {
        pthread_join(so->worker, NULL);
        pthread_mutex_lock(&so->mu);
        so->worker_active = 0;
        pthread_mutex_unlock(&so->mu);
    }
    if (so->ssl) SSL_free(so->ssl);
    bp_ssl_ctx_t *old_ctx = so->ctx;
    so->ctx = NULL;
    bp_ssl_ctx_unref(old_ctx);
    pthread_cond_destroy(&so->cv_to_c);
    pthread_cond_destroy(&so->cv_to_blood);
    pthread_mutex_destroy(&so->mu);
    pthread_mutex_destroy(&so->msg_mu);
    free(so->msg_buf.data);
    free(so->buf);
    free(so);
}

int32_t bp_ssl_drain_msgs(uint64_t soh, uint8_t *buf, size_t cap) {
    bp_ssl_obj_t *so = (bp_ssl_obj_t *)(uintptr_t)soh;
    pthread_mutex_lock(&so->msg_mu);
    int32_t cnt = so->msg_count;
    if (cnt <= 0 || so->msg_buf.len == 0) {
        pthread_mutex_unlock(&so->msg_mu);
        return 0;
    }
    if (so->msg_buf.len > (size_t)INT32_MAX - 4u) {
        so->msg_buf.len = 0;
        so->msg_count = 0;
        pthread_mutex_unlock(&so->msg_mu);
        return -1;
    }
    size_t need = 4u + so->msg_buf.len;
    if (buf && cap >= need) {
        uint32_t u = (uint32_t)cnt;
        buf[0] = (uint8_t)(u & 0xFF);
        buf[1] = (uint8_t)((u >> 8) & 0xFF);
        buf[2] = (uint8_t)((u >> 16) & 0xFF);
        buf[3] = (uint8_t)((u >> 24) & 0xFF);
        memcpy(buf + 4, so->msg_buf.data, so->msg_buf.len);
        so->msg_buf.len = 0;
        so->msg_count = 0;
    }
    pthread_mutex_unlock(&so->msg_mu);
    return (int32_t)need;
}

int32_t bp_ssl_verify_client_post_handshake(uint64_t soh) {
    bp_ssl_obj_t *so = (bp_ssl_obj_t *)(uintptr_t)soh;
    if (!so->server_side) {
        so->last_verify_code = 0;
        snprintf(so->last_lib, sizeof(so->last_lib), "SSL");
        so->last_reason[0] = '\0';
        snprintf(so->last_msg, sizeof(so->last_msg), "not server");
        return BP_SSL_ERR_SSL;
    }
#ifdef SSL_VERIFY_POST_HANDSHAKE
    ERR_clear_error();
    int r = SSL_verify_client_post_handshake(so->ssl);
    if (r == 0) {
        so->last_verify_code = 0;
        bp_ssl_capture_err(so->last_lib, sizeof(so->last_lib),
            so->last_reason, sizeof(so->last_reason),
            so->last_msg, sizeof(so->last_msg));
        return BP_SSL_ERR_SSL;
    }
    return BP_SSL_OK;
#else
    snprintf(so->last_lib, sizeof(so->last_lib), "SSL");
    so->last_reason[0] = '\0';
    snprintf(so->last_msg, sizeof(so->last_msg), "post handshake auth not supported");
    return BP_SSL_ERR_SSL;
#endif
}

int32_t bp_ssl_obj_is_init_finished(uint64_t soh) {
    bp_ssl_obj_t *so = (bp_ssl_obj_t *)(uintptr_t)soh;
    return SSL_is_init_finished(so->ssl) ? 1 : 0;
}

int32_t bp_ssl_sess_matches_ctx(uint64_t sh, uint64_t ch) {
    if (!sh) return 1;
    bp_ssl_sess_t *s = (bp_ssl_sess_t *)(uintptr_t)sh;
    bp_ssl_ctx_t *c = (bp_ssl_ctx_t *)(uintptr_t)ch;
    return (c && s->ctx_id == c->id) ? 1 : 0;
}

void bp_ssl_obj_set_ctx(uint64_t soh, uint64_t ch) {
    bp_ssl_obj_t *so = (bp_ssl_obj_t *)(uintptr_t)soh;
    bp_ssl_ctx_t *c = (bp_ssl_ctx_t *)(uintptr_t)ch;
    if (SSL_set_SSL_CTX(so->ssl, c->ctx) == NULL) return;
    SSL_set_msg_callback(so->ssl, c->has_msg_cb ? cb_msg : NULL);
    bp_ssl_ctx_ref(c);
    pthread_mutex_lock(&so->mu);
    bp_ssl_ctx_t *old = so->ctx;
    so->ctx = c;
    pthread_mutex_unlock(&so->mu);
    bp_ssl_ctx_unref(old);
}

/* Handshake worker (used only when server_side && ctx->has_sni_cb) */
static void *bp_ssl_hs_worker(void *arg) {
    bp_ssl_obj_t *so = (bp_ssl_obj_t *)arg;
    ERR_clear_error();
    errno = 0;
    int r = SSL_do_handshake(so->ssl);
    int32_t rc = (r == 1) ? BP_SSL_OK : bp_ssl_classify_err(so, r);
    pthread_mutex_lock(&so->mu);
    so->last_rc = rc;
    so->hs_ev = BSSL_EV_DONE;
    so->hs_state = 4;
    pthread_cond_signal(&so->cv_to_blood);
    pthread_mutex_unlock(&so->mu);
    return NULL;
}

static int32_t bp_ssl_hs_wait(bp_ssl_obj_t *so) {
    pthread_mutex_lock(&so->mu);
    while (so->hs_state != 2 && so->hs_state != 4) {
        pthread_cond_wait(&so->cv_to_blood, &so->mu);
    }
    int32_t ev = so->hs_ev;
    int done = (so->hs_state == 4);
    int need_join = (done && so->worker_active);
    pthread_mutex_unlock(&so->mu);
    if (need_join) {
        pthread_join(so->worker, NULL);
        pthread_mutex_lock(&so->mu);
        so->worker_active = 0;
        so->hs_state = 0;
        pthread_mutex_unlock(&so->mu);
    }
    return ev;
}

int32_t bp_ssl_handshake_start(uint64_t soh) {
    bp_ssl_obj_t *so = (bp_ssl_obj_t *)(uintptr_t)soh;
    pthread_mutex_lock(&so->mu);
    if (so->worker_active) {
        so->last_rc = BP_SSL_ERR_SSL;
        pthread_mutex_unlock(&so->mu);
        return BSSL_EV_DONE;
    }
    int need_sni = (so->server_side && so->ctx && so->ctx->has_sni_cb);
    if (!need_sni) {
        pthread_mutex_unlock(&so->mu);
        ERR_clear_error();
        errno = 0;
        int r = SSL_do_handshake(so->ssl);
        so->last_rc = (r == 1) ? BP_SSL_OK : bp_ssl_classify_err(so, r);
        return BSSL_EV_DONE;
    }
    so->sni_reply_alert = -1;
    so->sni_abort = 0;
    so->hs_state = 1;
    so->worker_active = 1;
    pthread_mutex_unlock(&so->mu);

    pthread_attr_t attr;
    pthread_attr_init(&attr);
    pthread_attr_setstacksize(&attr, 2 * 1024 * 1024);
    int r = pthread_create(&so->worker, &attr, bp_ssl_hs_worker, so);
    pthread_attr_destroy(&attr);
    if (r != 0) {
        pthread_mutex_lock(&so->mu);
        so->worker_active = 0;
        so->hs_state = 0;
        so->last_rc = BP_SSL_ERR_MEM;
        pthread_mutex_unlock(&so->mu);
        return BSSL_EV_DONE;
    }
    return bp_ssl_hs_wait(so);
}

int32_t bp_ssl_handshake_continue(uint64_t soh, int32_t alert, int32_t abort) {
    bp_ssl_obj_t *so = (bp_ssl_obj_t *)(uintptr_t)soh;
    if (!so->worker_active) return BSSL_EV_DONE;
    pthread_mutex_lock(&so->mu);
    so->sni_reply_alert = alert;
    if (abort == 1) {
        so->sni_abort = 1;
    } else if (abort == 2) {
        so->sni_abort = 2;
    } else {
        so->sni_abort = 0;
    }
    so->hs_state = 3;
    pthread_cond_signal(&so->cv_to_c);
    pthread_mutex_unlock(&so->mu);
    return bp_ssl_hs_wait(so);
}

int32_t bp_ssl_get_sni_name(uint64_t soh, uint8_t *buf, size_t cap) {
    bp_ssl_obj_t *so = (bp_ssl_obj_t *)(uintptr_t)soh;
    if (!so->sni_has_name) return -1;
    size_t n = strlen(so->sni_name);
    if (n > cap) n = cap;
    if (n > 0 && buf) memcpy(buf, so->sni_name, n);
    return (int32_t)n;
}

int32_t bp_ssl_obj_last_rc(uint64_t soh) {
    bp_ssl_obj_t *so = (bp_ssl_obj_t *)(uintptr_t)soh;
    return so->last_rc;
}

int32_t bp_ssl_obj_err_pack(uint64_t soh, int32_t *out_vcode, size_t out_vcode_n,
                            uint8_t *buf, size_t cap) {
    (void)out_vcode_n;
    bp_ssl_obj_t *so = (bp_ssl_obj_t *)(uintptr_t)soh;
    if (out_vcode) *out_vcode = so->last_verify_code;
    bp_sbuf_t sb = {0};
    sbuf_put_cstr(&sb, so->last_lib[0] ? so->last_lib : NULL);
    sbuf_put_cstr(&sb, so->last_reason[0] ? so->last_reason : NULL);
    sbuf_put_cstr(&sb, so->last_msg[0] ? so->last_msg : "SSL error");
    const char *vmsg = (so->last_verify_code != 0)
        ? X509_verify_cert_error_string(so->last_verify_code) : NULL;
    sbuf_put_cstr(&sb, vmsg);
    size_t n = (sb.len < cap) ? sb.len : cap;
    if (n > 0 && buf) memcpy(buf, sb.data, n);
    free(sb.data);
    return (int32_t)n;
}

int32_t bp_ssl_read(uint64_t soh, uint8_t *dst, size_t cap,
                    int32_t *out_n, size_t out_n_len) {
    (void)out_n_len;
    if (out_n) *out_n = 0;
    bp_ssl_obj_t *so = (bp_ssl_obj_t *)(uintptr_t)soh;
    if (so->worker_active) return BP_SSL_ERR_SSL;
    if (cap == 0) return BP_SSL_OK;
    int chunk = (cap > (size_t)INT_MAX) ? INT_MAX : (int)cap;
    ERR_clear_error();
    errno = 0;
    int r = SSL_read(so->ssl, dst, chunk);
    if (r > 0) {
        if (out_n) *out_n = (int32_t)r;
        return BP_SSL_OK;
    }
    so->last_rc = bp_ssl_classify_err(so, r);
    /* Zero-return is a clean EOF only once the peer's close_notify has
       arrived and ours has not been sent yet; once SSL_SENT_SHUTDOWN is
       set, CPython raises SSLZeroReturnError (_ssl.c). */
    if (so->last_rc == BP_SSL_ZERO_RETURN
        && (SSL_get_shutdown(so->ssl) & SSL_RECEIVED_SHUTDOWN)
        && !(SSL_get_shutdown(so->ssl) & SSL_SENT_SHUTDOWN)) {
        if (out_n) *out_n = 0;
        return BP_SSL_OK;
    }
    return so->last_rc;
}

int32_t bp_ssl_write(uint64_t soh, const uint8_t *src, size_t len,
                     int32_t *out_n, size_t out_n_len) {
    (void)out_n_len;
    if (out_n) *out_n = 0;
    bp_ssl_obj_t *so = (bp_ssl_obj_t *)(uintptr_t)soh;
    if (so->worker_active) return BP_SSL_ERR_SSL;
    if (len == 0) return BP_SSL_OK;
    int chunk = (len > (size_t)INT_MAX) ? INT_MAX : (int)len;
    size_t written = 0;
    ERR_clear_error();
    errno = 0;
    int r = SSL_write_ex(so->ssl, src, (size_t)chunk, &written);
    if (r == 1) {
        if (out_n) *out_n = (written > (size_t)INT32_MAX) ? INT32_MAX : (int32_t)written;
        return BP_SSL_OK;
    }
    so->last_rc = bp_ssl_classify_err(so, r);
    return so->last_rc;
}

int32_t bp_ssl_shutdown(uint64_t soh) {
    bp_ssl_obj_t *so = (bp_ssl_obj_t *)(uintptr_t)soh;
    if (so->worker_active) return BP_SSL_ERR_SSL;
    ERR_clear_error();
    errno = 0;
    int r = SSL_shutdown(so->ssl);
    if (r == 1) return BP_SSL_OK;
    if (r == 0) {
        /* Try second step to detect WANT_READ or immediate completion */
        errno = 0;
        r = SSL_shutdown(so->ssl);
        if (r == 1) return BP_SSL_OK;
    }
    so->last_rc = bp_ssl_classify_err(so, r);
    return so->last_rc;
}

int32_t bp_ssl_pending(uint64_t soh) {
    bp_ssl_obj_t *so = (bp_ssl_obj_t *)(uintptr_t)soh;
    return (int32_t)SSL_pending(so->ssl);
}

int32_t bp_ssl_get_cert_chain(uint64_t soh, int32_t verified, uint8_t *buf,
                              size_t cap) {
    bp_ssl_obj_t *so = (bp_ssl_obj_t *)(uintptr_t)soh;
    STACK_OF(X509) *chain = verified ? SSL_get0_verified_chain(so->ssl)
                                     : SSL_get_peer_cert_chain(so->ssl);
    X509 *peer = NULL;
    if (!verified && so->server_side) {
        peer = SSL_get1_peer_certificate(so->ssl);
    }
    int n = chain ? sk_X509_num(chain) : 0;
    if (n <= 0 && peer == NULL) {
        return 0;
    }
    int total_certs = n + (peer ? 1 : 0);
    bp_sbuf_t sb = {0};
    sbuf_put_i32(&sb, (int32_t)total_certs);
    if (peer) {
        unsigned char *der = NULL;
        int dlen = i2d_X509(peer, &der);
        if (dlen > 0 && der) {
            sbuf_put_strn(&sb, (const char *)der, dlen);
            OPENSSL_free(der);
        } else {
            sbuf_put_i32(&sb, 0);
        }
        X509_free(peer);
    }
    for (int i = 0; i < n; i++) {
        X509 *c = sk_X509_value(chain, i);
        unsigned char *der = NULL;
        int dlen = c ? i2d_X509(c, &der) : 0;
        if (dlen > 0 && der) {
            sbuf_put_strn(&sb, (const char *)der, dlen);
            OPENSSL_free(der);
        } else {
            sbuf_put_i32(&sb, 0);
        }
    }
    if (sb.data == NULL) {
        return -1;
    }
    size_t need = sb.len;
    if (buf && cap >= need) {
        memcpy(buf, sb.data, need);
    }
    free(sb.data);
    return (int32_t)need;
}

int32_t bp_ssl_version(uint64_t soh, uint8_t *buf, size_t cap) {
    bp_ssl_obj_t *so = (bp_ssl_obj_t *)(uintptr_t)soh;
    if (!SSL_is_init_finished(so->ssl)) return -1;
    const char *v = SSL_get_version(so->ssl);
    if (!v) return -1;
    size_t n = strlen(v);
    if (n > cap) n = cap;
    if (n > 0 && buf) memcpy(buf, v, n);
    return (int32_t)n;
}

int32_t bp_ssl_cipher(uint64_t soh, uint8_t *buf, size_t cap) {
    bp_ssl_obj_t *so = (bp_ssl_obj_t *)(uintptr_t)soh;
    const SSL_CIPHER *ci = SSL_get_current_cipher(so->ssl);
    if (!ci) return -1;
    bp_sbuf_t sb = {0};
    sbuf_put_cstr(&sb, SSL_CIPHER_get_name(ci));
    sbuf_put_cstr(&sb, SSL_CIPHER_get_version(ci));
    sbuf_put_i32(&sb, (int32_t)SSL_CIPHER_get_bits(ci, NULL));
    size_t n = (sb.len < cap) ? sb.len : cap;
    if (n > 0 && buf) memcpy(buf, sb.data, n);
    free(sb.data);
    return (int32_t)n;
}

int32_t bp_ssl_shared_ciphers(uint64_t soh, uint8_t *buf, size_t cap) {
    bp_ssl_obj_t *so = (bp_ssl_obj_t *)(uintptr_t)soh;
    if (!so->server_side) return -1;
    STACK_OF(SSL_CIPHER) *client = SSL_get_client_ciphers(so->ssl);
    if (!client) return -1;
    STACK_OF(SSL_CIPHER) *srv = SSL_get1_supported_ciphers(so->ssl);
    if (!srv) return -1;
    int nc = sk_SSL_CIPHER_num(client);
    int ns = sk_SSL_CIPHER_num(srv);
    int shared = 0;
    for (int i = 0; i < nc; i++) {
        uint32_t cid = SSL_CIPHER_get_id(sk_SSL_CIPHER_value(client, i));
        for (int j = 0; j < ns; j++) {
            if (SSL_CIPHER_get_id(sk_SSL_CIPHER_value(srv, j)) == cid) {
                shared++;
                break;
            }
        }
    }
    bp_sbuf_t sb = {0};
    sbuf_put_i32(&sb, (int32_t)shared);
    for (int i = 0; i < nc; i++) {
        const SSL_CIPHER *ci = sk_SSL_CIPHER_value(client, i);
        uint32_t cid = SSL_CIPHER_get_id(ci);
        int match = 0;
        for (int j = 0; j < ns; j++) {
            if (SSL_CIPHER_get_id(sk_SSL_CIPHER_value(srv, j)) == cid) {
                match = 1;
                break;
            }
        }
        if (!match) continue;
        sbuf_put_cstr(&sb, SSL_CIPHER_get_name(ci));
        sbuf_put_cstr(&sb, SSL_CIPHER_get_version(ci));
        sbuf_put_i32(&sb, (int32_t)SSL_CIPHER_get_bits(ci, NULL));
    }
    sk_SSL_CIPHER_free(srv);
    size_t cpy = (sb.len < cap) ? sb.len : cap;
    if (cpy > 0 && buf) memcpy(buf, sb.data, cpy);
    int32_t total = (sb.len > (size_t)INT32_MAX) ? -1 : (int32_t)sb.len;
    free(sb.data);
    return total;
}

int32_t bp_ssl_selected_alpn(uint64_t soh, uint8_t *buf, size_t cap) {
    bp_ssl_obj_t *so = (bp_ssl_obj_t *)(uintptr_t)soh;
    const unsigned char *p = NULL;
    unsigned int len = 0;
    SSL_get0_alpn_selected(so->ssl, &p, &len);
    if (!p || len == 0) return -1;
    size_t n = ((size_t)len < cap) ? (size_t)len : cap;
    memcpy(buf, p, n);
    return (int32_t)n;
}

int32_t bp_ssl_getpeercert(uint64_t soh, int32_t binary_form,
                           uint8_t *buf, size_t cap) {
    bp_ssl_obj_t *so = (bp_ssl_obj_t *)(uintptr_t)soh;
    if (!SSL_is_init_finished(so->ssl)) return -3;
    X509 *cert = SSL_get1_peer_certificate(so->ssl);
    if (!cert) return -1;
    if (binary_form) {
        unsigned char *der = NULL;
        int dlen = i2d_X509(cert, &der);
        X509_free(cert);
        if (dlen < 0 || !der) return -1;
        size_t cpy = ((size_t)dlen < cap) ? (size_t)dlen : cap;
        if (cpy > 0 && buf) memcpy(buf, der, cpy);
        OPENSSL_free(der);
        return (int32_t)dlen;
    }
    if (so->ctx && so->ctx->verify_mode == 0) {
        /* CERT_NONE: CPython returns empty dict {} (indicated by -2) */
        X509_free(cert);
        return -2;
    }
    bp_sbuf_t sb = {0};
    sbuf_put_x509(&sb, cert);
    X509_free(cert);
    size_t cpy = (sb.len < cap) ? sb.len : cap;
    if (cpy > 0 && buf) memcpy(buf, sb.data, cpy);
    int32_t total = (sb.len > (size_t)INT32_MAX) ? -1 : (int32_t)sb.len;
    free(sb.data);
    return total;
}

int32_t bp_ssl_channel_binding(uint64_t soh, uint8_t *buf, size_t cap) {
    bp_ssl_obj_t *so = (bp_ssl_obj_t *)(uintptr_t)soh;
    /* CPython exposes the first Finished message here even on TLS 1.3. */
    int reused = SSL_session_reused(so->ssl);
    size_t n = 0;
    if ((so->server_side && !reused) || (!so->server_side && reused)) {
        n = SSL_get_peer_finished(so->ssl, buf, cap);
    } else {
        n = SSL_get_finished(so->ssl, buf, cap);
    }
    if (n == 0) return -1;
    if (n > cap) n = cap;
    return (int32_t)n;
}

uint64_t bp_ssl_get_session(uint64_t soh) {
    bp_ssl_obj_t *so = (bp_ssl_obj_t *)(uintptr_t)soh;
    SSL_SESSION *orig = SSL_get0_session(so->ssl);
    if (!orig) return 0;
    SSL_SESSION *s = SSL_SESSION_dup(orig);
    if (!s) { ERR_clear_error(); return 0; }
    bp_ssl_sess_t *wrap = (bp_ssl_sess_t *)calloc(1, sizeof(bp_ssl_sess_t));
    if (!wrap) { SSL_SESSION_free(s); return 0; }
    wrap->sess = s;
    wrap->ctx_id = so->ctx ? so->ctx->id : 0;
    return (uint64_t)(uintptr_t)wrap;
}

int32_t bp_ssl_set_session(uint64_t soh, uint64_t sess_h) {
    bp_ssl_obj_t *so = (bp_ssl_obj_t *)(uintptr_t)soh;
    bp_ssl_sess_t *s = (bp_ssl_sess_t *)(uintptr_t)sess_h;
    if (!s || !s->sess) {
        return SSL_set_session(so->ssl, NULL) ? 1 : 0;
    }
    SSL_SESSION *dup = SSL_SESSION_dup(s->sess);
    if (dup) {
        int r = SSL_set_session(so->ssl, dup);
        SSL_SESSION_free(dup);
        return r ? 1 : 0;
    }
    ERR_clear_error();
    return SSL_set_session(so->ssl, s->sess) ? 1 : 0;
}

int32_t bp_ssl_session_reused(uint64_t soh) {
    bp_ssl_obj_t *so = (bp_ssl_obj_t *)(uintptr_t)soh;
    return SSL_session_reused(so->ssl) ? 1 : 0;
}

int32_t bp_ssl_set_fd_nonblock(int32_t fd, int32_t nonblock) {
    int fl = fcntl((int)fd, F_GETFL, 0);
    if (fl < 0) return -1;
    int was_nb = (fl & O_NONBLOCK) ? 1 : 0;
    int nfl = nonblock ? (fl | O_NONBLOCK) : (fl & ~O_NONBLOCK);
    if (nfl != fl) fcntl((int)fd, F_SETFL, nfl);
    return was_nb;
}
