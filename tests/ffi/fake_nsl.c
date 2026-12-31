/* A stand-in for libnsl with one small NIS domain, for nis_test.py. */
#include <stdlib.h>
#include <string.h>

struct callback {
    int (*each)(int status, char *key, int key_len, char *value,
        int value_len, char *data);
    char *data;
};

struct map_list {
    char *name;
    struct map_list *next;
};

static const struct {
    const char *map, *key, *value;
    int key_len, value_len;
} ITEMS[] = {
    {"passwd.byname", "ann", "ann:x:1", 3, 7},
    {"passwd.byname", "b\xe9", "caf\xe9", 2, 4},
    /* Maps such as this one count the NUL after each key and value. */
    {"mail.aliases", "root", "ann", 5, 4},
    {"odd", "k\0k", "v\0v", 3, 3},
};
enum { ITEM_COUNT = sizeof ITEMS / sizeof ITEMS[0] };

enum { NO_DOMAIN_SET = 12, NO_DOMAIN = 3, NO_MAP = 4, NO_KEY = 5 };

static char *copy(const char *text, int len) {
    char *out = calloc(1, (size_t)len + 1);
    if (out == NULL) { abort(); }
    memcpy(out, text, (size_t)len);
    return out;
}

const char *yperr_string(int code) {
    switch (code) {
    case NO_DOMAIN_SET: return "no domain set";
    case NO_DOMAIN: return "no such domain";
    case NO_MAP: return "no such map";
    default: return "no such key";
    }
}

int yp_get_default_domain(char **out) {
    *out = getenv("FAKE_NIS_DOMAIN");
    return *out == NULL ? NO_DOMAIN_SET : 0;
}

int yp_match(const char *domain, const char *map, const char *key,
    int key_len, char **value, int *value_len) {
    int code = NO_MAP;
    if (strcmp(domain, "dom") != 0) { return NO_DOMAIN; }
    for (int i = 0; i < ITEM_COUNT; i++) {
        if (strcmp(ITEMS[i].map, map) != 0) { continue; }
        code = NO_KEY;
        if (ITEMS[i].key_len != key_len) { continue; }
        if (memcmp(ITEMS[i].key, key, (size_t)key_len) != 0) { continue; }
        *value = copy(ITEMS[i].value, ITEMS[i].value_len);
        *value_len = ITEMS[i].value_len;
        return 0;
    }
    return code;
}

int yp_all(const char *domain, const char *map, const struct callback *cb) {
    int code = NO_MAP;
    if (strcmp(domain, "dom") != 0) { return NO_DOMAIN; }
    for (int i = 0; i < ITEM_COUNT; i++) {
        if (strcmp(ITEMS[i].map, map) != 0) { continue; }
        code = 0;
        char *key = copy(ITEMS[i].key, ITEMS[i].key_len);
        char *value = copy(ITEMS[i].value, ITEMS[i].value_len);
        int stop = cb->each(1, key, ITEMS[i].key_len, value,
            ITEMS[i].value_len, cb->data);
        free(key);
        free(value);
        if (stop) { break; }
    }
    return code;
}

int yp_master(const char *domain, const char *map, char **server) {
    if (strcmp(domain, "dom") != 0) { return NO_DOMAIN; }
    if (strcmp(map, "group.byname") != 0) { return NO_MAP; }
    *server = copy("server", 6);
    return 0;
}

int yp_maplist(const char *domain, struct map_list **out) {
    static const char *const names[] = {"odd", "mail.aliases",
        "passwd.byname"};
    struct map_list *head = NULL;
    if (strcmp(domain, "dom") != 0) { return NO_DOMAIN; }
    for (int i = 0; i < 3; i++) {
        struct map_list *entry = malloc(sizeof *entry);
        if (entry == NULL) { abort(); }
        entry->name = copy(names[i], (int)strlen(names[i]));
        entry->next = head;
        head = entry;
    }
    *out = head;
    return 0;
}
