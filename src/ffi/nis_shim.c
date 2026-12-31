/*
 * Pure C11 shim for Python's `nis` module: the client calls of Sun's Yellow
 * Pages, from whichever libnsl the host has.
 *
 * The library is loaded with `dlopen` at import, so bpython needs neither it
 * nor its header to build. Without it `import nis` raises
 * ModuleNotFoundError.
 */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <pthread.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

/* From <rpcsvc/yp.h> and <rpcsvc/ypclnt.h>. */
#define YP_TRUE 1
#define YPERR_RESRC 5

struct ypmaplist { char *map; struct ypmaplist *next; };

struct ypall_callback {
    int (*foreach)(int, char *, int, char *, int, char *);
    char *data;
};

static struct {
    int loaded;
    int (*get_default_domain)(char **);
    int (*match)(const char *, const char *, const char *, int, char **,
        int *);
    int (*all)(const char *, const char *, const struct ypall_callback *);
    int (*master)(const char *, const char *, char **);
    int (*maplist)(const char *, struct ypmaplist **);
    const char *(*error_text)(int);
} g_yp;

static pthread_once_t g_yp_once = PTHREAD_ONCE_INIT;

/* Stores the address of a function; ISO C has no cast for that. In glibc's
 * own libnsl these functions are only there for old programs, and dlsym
 * does not see them without the version: that of the first glibc for x86-64
 * and for arm64. */
static int find(void *lib, const char *name, void *slot) {
    void *address = dlsym(lib, name);
    if (address == NULL) { address = dlvsym(lib, name, "GLIBC_2.2.5"); }
    if (address == NULL) { address = dlvsym(lib, name, "GLIBC_2.17"); }
    memcpy(slot, &address, sizeof(address));
    return address != NULL;
}

static void load_yp(void) {
    static const char *const names[] = {
        "libnsl.so.3", "libnsl.so.2", "libnsl.so.1", "libnsl.so",
    };
    for (size_t i = 0; i < sizeof(names) / sizeof(names[0]); i++) {
        void *lib = dlopen(names[i], RTLD_LAZY | RTLD_LOCAL);
        if (lib == NULL) { continue; }
        if (find(lib, "yp_get_default_domain", &g_yp.get_default_domain)
            && find(lib, "yp_match", &g_yp.match)
            && find(lib, "yp_all", &g_yp.all)
            && find(lib, "yp_master", &g_yp.master)
            && find(lib, "yp_maplist", &g_yp.maplist)
            && find(lib, "yperr_string", &g_yp.error_text)) {
            g_yp.loaded = 1;
            return;
        }
        dlclose(lib);
    }
}

int32_t bp_nis_available(void) {
    pthread_once(&g_yp_once, load_yp);
    return g_yp.loaded;
}

/* ---- results ------------------------------------------------------------- */

/* The bytes of this thread's last answer, until bp_nis_take fetches them. */
static _Thread_local struct {
    uint8_t *bytes;
    size_t len, cap;
} t_answer;

static void drop_answer(void) {
    free(t_answer.bytes);
    memset(&t_answer, 0, sizeof(t_answer));
}

static int answer_add(const void *bytes, size_t len) {
    if (len > t_answer.cap - t_answer.len) {
        size_t cap = 2 * t_answer.cap + len;
        uint8_t *grown = realloc(t_answer.bytes, cap);
        if (grown == NULL) { return 0; }
        t_answer.bytes = grown;
        t_answer.cap = cap;
    }
    if (len > 0) { memcpy(t_answer.bytes + t_answer.len, bytes, len); }
    t_answer.len += len;
    return 1;
}

/* Adds one item: its length as 4 bytes in this machine's order, then it. */
static int answer_add_item(const char *text, int len) {
    uint32_t size = len > 0 ? (uint32_t)len : 0;
    return answer_add(&size, sizeof(size)) && answer_add(text, size);
}

uint64_t bp_nis_answer_size(void) { return t_answer.len; }

/* Copies the answer and forgets it. */
void bp_nis_take(uint8_t *out, size_t cap) {
    size_t len = t_answer.len < cap ? t_answer.len : cap;
    if (len > 0) { memcpy(out, t_answer.bytes, len); }
    drop_answer();
}

/* ---- calls --------------------------------------------------------------- */

/* All names end in a NUL that their lengths include. The calls return an
 * error number of ypclnt.h, 0 for success, and leave their items behind. */

int32_t bp_nis_default_domain(void) {
    char *domain = NULL;
    int err = g_yp.get_default_domain(&domain);
    drop_answer();
    if (err != 0) { return err; }
    return answer_add_item(domain, (int)strlen(domain)) ? 0 : YPERR_RESRC;
}

/* `with_nul` is set for maps whose keys and values end in a NUL. */
int32_t bp_nis_match(const uint8_t *domain, size_t domain_len,
    const uint8_t *map, size_t map_len, const uint8_t *key, size_t key_len,
    int32_t with_nul) {
    (void)domain_len;
    (void)map_len;
    char *value = NULL;
    int len = 0;
    int size = (int)(with_nul ? key_len : key_len - 1);
    drop_answer();
    int err = g_yp.match((const char *)domain, (const char *)map,
        (const char *)key, size, &value, &len);
    if (err != 0) { return err; }
    int added = answer_add_item(value, with_nul ? len - 1 : len);
    free(value);
    return added ? 0 : YPERR_RESRC;
}

static int without_nul(const char *text, int len) {
    return len > 0 && text[len - 1] == '\0' ? len - 1 : len;
}

/* Returns nonzero to end the enumeration. */
static int add_entry(int status, char *key, int key_len, char *value,
    int value_len, char *data) {
    if (status != YP_TRUE) { return 1; }
    int with_nul = *(int *)(void *)data;
    if (with_nul) {
        key_len = without_nul(key, key_len);
        value_len = without_nul(value, value_len);
    }
    return !(answer_add_item(key, key_len)
        && answer_add_item(value, value_len));
}

/* Leaves the keys and values of a map behind, by turns. */
int32_t bp_nis_all(const uint8_t *domain, size_t domain_len,
    const uint8_t *map, size_t map_len, int32_t with_nul) {
    (void)domain_len;
    (void)map_len;
    int flag = with_nul;
    struct ypall_callback each = { add_entry, (char *)(void *)&flag };
    drop_answer();
    return g_yp.all((const char *)domain, (const char *)map, &each);
}

/* Whether some server is the master of the map. */
int32_t bp_nis_has_master(const uint8_t *domain, size_t domain_len,
    const uint8_t *map, size_t map_len) {
    (void)domain_len;
    (void)map_len;
    char *server = NULL;
    (void)g_yp.master((const char *)domain, (const char *)map, &server);
    int found = server != NULL;
    free(server);
    return found;
}

/* Leaves the names of all maps behind. */
int32_t bp_nis_maps(const uint8_t *domain, size_t domain_len) {
    (void)domain_len;
    struct ypmaplist *maps = NULL;
    drop_answer();
    int err = g_yp.maplist((const char *)domain, &maps);
    if (err != 0) { return err; }
    int added = 1;
    while (maps != NULL) {
        struct ypmaplist *next = maps->next;
        added = added && answer_add_item(maps->map, (int)strlen(maps->map));
        free(maps->map);
        free(maps);
        maps = next;
    }
    return added ? 0 : YPERR_RESRC;
}

/* Copies the text of an error number. Returns its length. */
int32_t bp_nis_error_text(int32_t err, uint8_t *out, size_t cap) {
    const char *text = g_yp.error_text(err);
    size_t len = text != NULL ? strlen(text) : 0;
    if (len > cap) { len = cap; }
    if (len > 0) { memcpy(out, text, len); }
    return (int32_t)len;
}
