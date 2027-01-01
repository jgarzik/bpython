/* Argument parsing of the C API for functions that Argument Clinic made: they
 * get their arguments in an array and leave names and errors to these. */
#include "capi.h"

#include <stdio.h>
#include <string.h>

/* ---- text ---------------------------------------------------------------- */

static uint32_t character(const void *data, unsigned kind, Py_ssize_t i) {
    if (kind == 1) { return ((const uint8_t *)data)[i]; }
    if (kind == 2) { return ((const uint16_t *)data)[i]; }
    return ((const uint32_t *)data)[i];
}

int capi_PyUnicode_CompareWithASCIIString(PyObject *v, const char *text) {
    const struct text *s = (const struct text *)(const void *)v;
    const void *data = capi_text_data(s);
    size_t length = strlen(text);
    size_t own = (size_t)s->length;
    for (size_t i = 0; i < own && i < length; i++) {
        uint32_t a = character(data, capi_text_kind(s), (Py_ssize_t)i);
        uint32_t b = (uint8_t)text[i];
        if (a != b) { return a < b ? -1 : 1; }
    }
    return own < length ? -1 : own > length;
}

/* Whether a keyword, which may be any object, is the UTF-8 text `name`. */
static int is_named(PyObject *keyword, const char *name) {
    if (!capi_is(keyword, CAPI_FLAG_STR)) { return 0; }
    const struct text *s = (const struct text *)(const void *)keyword;
    if (capi_text_is_ascii(s)) {
        return capi_PyUnicode_CompareWithASCIIString(keyword, name) == 0;
    }
    Py_ssize_t size = 0;
    const char *text = capi_PyUnicode_AsUTF8AndSize(keyword, &size);
    if (text == NULL) {
        capi_PyErr_Clear();
        return 0;
    }
    return strlen(name) == (size_t)size && memcmp(text, name, (size_t)size) == 0;
}

/* ---- positional arguments ------------------------------------------------ */

int capi__PyArg_CheckPositional(const char *name, Py_ssize_t given,
    Py_ssize_t least, Py_ssize_t most) {
    if (given >= least && given <= most) { return 1; }
    Py_ssize_t wanted = given < least ? least : most;
    const char *bound = least == most ? "" : given < least ? "at least "
        : "at most ";
    const char *plural = wanted == 1 ? "" : "s";
    char text[512];
    if (name != NULL) {
        (void)snprintf(text, sizeof(text),
            "%.200s expected %s%lld argument%s, got %lld", name, bound,
            (long long)wanted, plural, (long long)given);
    } else {
        (void)snprintf(text, sizeof(text),
            "unpacked tuple should have %s%lld element%s, but has %lld", bound,
            (long long)wanted, plural, (long long)given);
    }
    capi__PyBp_TypeError(text);
    return 0;
}

/* ---- keyword arguments --------------------------------------------------- */

/* The arguments of one call. Keywords come from a dict, or as a tuple of
 * names whose values are behind the positional arguments. */
struct call {
    PyObject *const *values;
    Py_ssize_t given;       /* positional arguments */
    Py_ssize_t keywords;    /* keyword arguments not found yet */
    PyObject *dict;
    const struct tuple *names;
};

/* The names of a function's parameters. The first `unnamed` ones, whose names
 * are empty, are positional only. */
struct parameters {
    const char *const *names;
    int unnamed, count;
    char function[210];     /* as errors name it */
};

static void read_parameters(struct parameters *p,
    const struct capi_parser *parser) {
    p->names = parser->keywords;
    p->unnamed = p->count = 0;
    while (p->names[p->unnamed] != NULL && *p->names[p->unnamed] == '\0') {
        p->unnamed++;
    }
    while (p->names[p->count] != NULL) { p->count++; }
    (void)snprintf(p->function, sizeof(p->function), "%.200s%s",
        parser->function != NULL ? parser->function : "function",
        parser->function != NULL ? "()" : "");
}

/* The value of the keyword argument `name`, borrowed, or NULL. */
static PyObject *find_keyword(const struct call *c, const char *name) {
    if (c->dict != NULL) { return capi_PyDict_GetItemString(c->dict, name); }
    if (c->names == NULL) { return NULL; }
    for (Py_ssize_t i = 0; i < c->names->size; i++) {
        if (is_named(c->names->items[i], name)) {
            return c->values[c->given + i];
        }
    }
    return NULL;
}

static int too_many_arguments(const struct parameters *p,
    const struct call *c) {
    char text[512];
    (void)snprintf(text, sizeof(text),
        "%s takes at most %d %sargument%s (%lld given)", p->function, p->count,
        c->given == 0 ? "keyword " : "", p->count == 1 ? "" : "s",
        (long long)(c->given + c->keywords));
    capi__PyBp_TypeError(text);
    return 0;
}

static int wrong_positional(const struct parameters *p, const char *bound,
    int wanted, Py_ssize_t given) {
    char text[512];
    if (wanted == 0) {
        (void)snprintf(text, sizeof(text), "%s takes no positional arguments",
            p->function);
    } else {
        (void)snprintf(text, sizeof(text),
            "%s takes %s %d positional argument%s (%lld given)", p->function,
            bound, wanted, wanted == 1 ? "" : "s", (long long)given);
    }
    capi__PyBp_TypeError(text);
    return 0;
}

static int check_counts(const struct parameters *p, const struct call *c,
    int least, int most) {
    if (c->given + c->keywords > p->count) { return too_many_arguments(p, c); }
    if (c->given > most) {
        return wrong_positional(p, least < most ? "at most" : "exactly", most,
            c->given);
    }
    int needed = p->unnamed < least ? p->unnamed : least;
    if (c->given < needed) {
        return wrong_positional(p, needed < most ? "at least" : "exactly",
            needed, c->given);
    }
    return 1;
}

/* Reports a keyword that is no parameter, or one given by position too. */
static void wrong_keyword(const struct parameters *p, const struct call *c,
    const struct capi_parser *parser) {
    for (int i = p->unnamed; i < c->given; i++) {
        if (find_keyword(c, p->names[i]) == NULL) { continue; }
        char text[512];
        (void)snprintf(text, sizeof(text),
            "argument for %s given by name ('%.200s') and position (%d)",
            p->function, p->names[i], i + 1);
        capi__PyBp_TypeError(text);
        return;
    }
    const char *function = parser->function != NULL ? p->function
        : "this function";
    PyObject *names = c->dict != NULL ? c->dict
        : (PyObject *)(uintptr_t)c->names;
    capi__PyBp_WrongKeyword(names, p->names + p->unnamed, function);
}

/* Puts the arguments of a call where its parameters are: into `out`, unless
 * those given are all of them already. A parameter without an argument gets
 * NULL. Parameters up to `least` need an argument, and `named` ones of those
 * behind the first `most`, which are keyword only. */
PyObject *const *capi__PyArg_UnpackKeywords(PyObject *const *args,
    Py_ssize_t given, PyObject *dict, PyObject *names,
    struct capi_parser *parser, int least, int most, int named,
    PyObject **out) {
    if (parser == NULL
        || (names != NULL && !capi_is(names, CAPI_FLAG_TUPLE))) {
        capi__PyBp_SystemError("bad argument to internal function");
        return NULL;
    }
    struct call c = { .values = args, .given = given, .dict = dict,
        .names = (const struct tuple *)(const void *)names };
    if (dict != NULL) { c.keywords = capi_PyDict_Size(dict); }
    else if (names != NULL) { c.keywords = c.names->size; }
    if (args == NULL && given == 0) { args = out; }
    if (c.keywords == 0 && named == 0 && least <= given && given <= most) {
        return args;
    }

    struct parameters p;
    read_parameters(&p, parser);
    if (!check_counts(&p, &c, least, most)) { return NULL; }
    for (Py_ssize_t i = 0; i < given; i++) { out[i] = args[i]; }

    int needed = named != 0 ? most + named : least;
    int first = given > p.unnamed ? (int)given : p.unnamed;
    for (int i = (int)given; i < first; i++) { out[i] = NULL; }
    for (int i = first; i < p.count; i++) {
        if (c.keywords == 0 && i >= needed) {
            out[i] = NULL;
            continue;
        }
        out[i] = c.keywords != 0 ? find_keyword(&c, p.names[i]) : NULL;
        if (out[i] != NULL) {
            c.keywords--;
        } else if (i < least || (most <= i && i < needed)) {
            char text[512];
            (void)snprintf(text, sizeof(text),
                "%s missing required argument '%.200s' (pos %d)", p.function,
                p.names[i], i + 1);
            capi__PyBp_TypeError(text);
            return NULL;
        }
    }
    if (c.keywords == 0) { return out; }
    wrong_keyword(&p, &c, parser);
    return NULL;
}
