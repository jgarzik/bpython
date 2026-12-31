/*
 * Pure C11 shim for Python's `_crypt` and `spwd` modules.
 *
 * `crypt_r` comes from whichever libcrypt the host has, loaded with
 * `dlopen` at import, so bpython needs neither the library nor its header
 * to build. Without it `import _crypt` raises ModuleNotFoundError.
 */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <pthread.h>
#include <shadow.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

/* At least as large as `struct crypt_data` of glibc (131,232 bytes) and
 * libxcrypt (32,768). Both want it zeroed before the first use. */
#define CRYPT_DATA_SIZE (256u * 1024u)

#define SHADOW_NUMBERS 7

typedef char *(*crypt_r_fn)(const char *, const char *, void *);

static pthread_once_t g_crypt_once = PTHREAD_ONCE_INIT;
static crypt_r_fn g_crypt_r = NULL;

static void load_crypt(void) {
    static const char *const names[] = {
        "libcrypt.so.2", "libcrypt.so.1", "libcrypt.so",
    };
    for (size_t i = 0; i < sizeof(names) / sizeof(names[0]); i++) {
        void *lib = dlopen(names[i], RTLD_LAZY | RTLD_LOCAL);
        if (lib == NULL) { continue; }
        void *sym = dlsym(lib, "crypt_r");
        if (sym != NULL) {
            memcpy(&g_crypt_r, &sym, sizeof(g_crypt_r));
            return;
        }
        dlclose(lib);
    }
}

int32_t bp_crypt_available(void) {
    pthread_once(&g_crypt_once, load_crypt);
    return g_crypt_r != NULL;
}

/* `word` and `salt` end in a NUL that their lengths include. Returns the
 * length of the hash written to `out`, or -1 with errno set. */
int32_t bp_crypt(const uint8_t *word, size_t word_len, const uint8_t *salt,
    size_t salt_len, uint8_t *out, size_t out_cap) {
    (void)word_len;
    (void)salt_len;
    void *data = calloc(1, CRYPT_DATA_SIZE);
    if (data == NULL) { return -1; }
    errno = 0;
    const char *hash = g_crypt_r((const char *)word, (const char *)salt, data);
    int32_t n = -1;
    if (hash != NULL) {
        size_t len = strlen(hash);
        if (len <= out_cap) {
            memcpy(out, hash, len);
            n = (int32_t)len;
        } else {
            errno = ERANGE;
        }
    }
    int saved = errno;
    /* The work area holds key material. */
    explicit_bzero(data, CRYPT_DATA_SIZE);
    free(data);
    errno = saved;
    return n;
}

/* One entry is its name, a NUL, its password, a NUL. Returns the bytes
 * used, or 0 if they do not fit. */
static size_t pack_shadow(const struct spwd *sp, uint8_t *out, size_t cap,
    int64_t *numbers) {
    const char *name = sp->sp_namp != NULL ? sp->sp_namp : "";
    const char *password = sp->sp_pwdp != NULL ? sp->sp_pwdp : "";
    size_t name_len = strlen(name) + 1;
    size_t password_len = strlen(password) + 1;
    if (name_len + password_len > cap) { return 0; }
    memcpy(out, name, name_len);
    memcpy(out + name_len, password, password_len);
    numbers[0] = sp->sp_lstchg;
    numbers[1] = sp->sp_min;
    numbers[2] = sp->sp_max;
    numbers[3] = sp->sp_warn;
    numbers[4] = sp->sp_inact;
    numbers[5] = sp->sp_expire;
    numbers[6] = (long)sp->sp_flag;
    return name_len + password_len;
}

/* getspnam() and getspent() share static storage and a file position. */
static pthread_mutex_t g_shadow_mu = PTHREAD_MUTEX_INITIALIZER;

/* Looks up `name`, which ends in a NUL. Returns the bytes packed, 0 when
 * there is no such entry, or -1 with errno set; ERANGE asks for more room. */
int32_t bp_getspnam(const uint8_t *name, size_t name_len, uint8_t *out,
    size_t out_cap, int64_t *numbers, size_t numbers_len) {
    (void)name_len;
    if (numbers_len < SHADOW_NUMBERS) { errno = EINVAL; return -1; }
    pthread_mutex_lock(&g_shadow_mu);
    errno = 0;
    const struct spwd *sp = getspnam((const char *)name);
    int32_t n = errno != 0 ? -1 : 0;
    if (sp != NULL) {
        n = (int32_t)pack_shadow(sp, out, out_cap, numbers);
        if (n == 0) { errno = ERANGE; n = -1; }
    }
    int saved = errno;
    pthread_mutex_unlock(&g_shadow_mu);
    errno = saved;
    return n;
}

/* Packs every entry, with its numbers in `numbers`. Returns the count, or
 * -1 when either buffer is too small. */
int32_t bp_getspall(uint8_t *out, size_t out_cap, int64_t *numbers,
    size_t numbers_len) {
    pthread_mutex_lock(&g_shadow_mu);
    size_t pos = 0;
    int32_t count = 0;
    const struct spwd *sp;
    setspent();
    while ((sp = getspent()) != NULL) {
        size_t at = (size_t)count * SHADOW_NUMBERS;
        size_t used = at + SHADOW_NUMBERS > numbers_len
            ? 0 : pack_shadow(sp, out + pos, out_cap - pos, numbers + at);
        if (used == 0) { count = -1; break; }
        pos += used;
        count++;
    }
    endspent();
    pthread_mutex_unlock(&g_shadow_mu);
    return count;
}
