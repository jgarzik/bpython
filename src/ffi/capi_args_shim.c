/* Argument parsing of the C API: the functions with a format string and a
 * variable number of places for the results. */
#include "capi.h"

#include <limits.h>
#include <stdio.h>
#include <string.h>

/* What the errors of one call say about the function. */
struct parser {
    const char *format;     /* what is left of it */
    const char *function;   /* the name behind ':', or NULL */
    const char *message;    /* the text behind ';', or NULL */
    int index;              /* number of the current argument, from 1 */
    char error[256];
};

/* Whether each unit of the format is one that parse_one knows. Any other,
 * like the modifier in "s#" or "O!", changes how many places follow and what
 * they are, so nothing may be stored before this is clear. */
static int is_supported(const char *format) {
    size_t known = strspn(format, "szilOSU|");
    return format[known] == '\0' || format[known] == ':'
        || format[known] == ';';
}

static int count_arguments(const char *format, int *least) {
    int count = 0;
    *least = -1;
    for (const char *c = format; *c != '\0' && *c != ':' && *c != ';'; c++) {
        if (*c == '|') {
            *least = count;
        } else if ((*c >= 'a' && *c <= 'z') || (*c >= 'A' && *c <= 'Z')) {
            count++;
        }
    }
    if (*least < 0) { *least = count; }
    return count;
}

static void read_names(struct parser *p) {
    const char *colon = strchr(p->format, ':');
    const char *semicolon = strchr(p->format, ';');
    p->function = colon != NULL ? colon + 1 : NULL;
    p->message = semicolon != NULL ? semicolon + 1 : NULL;
}

static int wrong_count(const struct parser *p, int least, int most,
    Py_ssize_t given) {
    char text[256];
    if (p->message != NULL) {
        (void)snprintf(text, sizeof(text), "%s", p->message);
    } else {
        int wanted = given < least ? least : most;
        (void)snprintf(text, sizeof(text),
            "%.150s%s takes %s %d argument%s (%lld given)",
            p->function != NULL ? p->function : "function",
            p->function != NULL ? "()" : "",
            least == most ? "exactly" : given < least ? "at least" : "at most",
            wanted, wanted == 1 ? "" : "s", (long long)given);
    }
    capi__PyBp_TypeError(text);
    return 0;
}

static int wrong_argument(const struct parser *p) {
    if (capi_PyErr_Occurred() != NULL) { return 0; }
    char text[512];
    if (p->message != NULL) {
        (void)snprintf(text, sizeof(text), "%s", p->message);
    } else {
        (void)snprintf(text, sizeof(text), "%.200s%sargument %d %.256s",
            p->function != NULL ? p->function : "",
            p->function != NULL ? "() " : "", p->index, p->error);
    }
    capi__PyBp_TypeError(text);
    return 0;
}

static int must_be(struct parser *p, const char *wanted, const PyObject *v) {
    (void)snprintf(p->error, sizeof(p->error), "must be %.50s, not %.50s",
        wanted, v == capi_none ? "None" : v->type->name);
    return 0;
}

static int parse_text(struct parser *p, PyObject *v, const char **out,
    int none_too) {
    if (none_too && v == capi_none) {
        *out = NULL;
        return 1;
    }
    if (!capi_is(v, CAPI_FLAG_STR)) {
        return must_be(p, none_too ? "str or None" : "str", v);
    }
    Py_ssize_t size = 0;
    const char *text = capi_PyUnicode_AsUTF8AndSize(v, &size);
    if (text == NULL) { return 0; }
    if (strlen(text) != (size_t)size) {
        capi__PyBp_ValueError("embedded null character");
        return 0;
    }
    *out = text;
    return 1;
}

static int parse_object(struct parser *p, PyObject *v, PyObject **out,
    unsigned long flag, const char *wanted) {
    if (!capi_is(v, flag)) { return must_be(p, wanted, v); }
    *out = v;
    return 1;
}

static int parse_long(PyObject *v, long *out) {
    *out = capi_PyLong_AsLong(v);
    return *out != -1 || capi_PyErr_Occurred() == NULL;
}

static int parse_int(PyObject *v, int *out) {
    long n;
    if (!parse_long(v, &n)) { return 0; }
    if (n > INT_MAX || n < INT_MIN) {
        capi__PyBp_OverflowError(n > 0
            ? "signed integer is greater than maximum"
            : "signed integer is less than minimum");
        return 0;
    }
    *out = (int)n;
    return 1;
}

/* Converts one argument by the next letter of the format. */
static int parse_one(struct parser *p, PyObject *v, va_list *places) {
    char letter = *p->format++;
    switch (letter) {
    case 's':
    case 'z':
        return parse_text(p, v, va_arg(*places, const char **), letter == 'z');
    case 'i':
        return parse_int(v, va_arg(*places, int *));
    case 'l':
        return parse_long(v, va_arg(*places, long *));
    case 'O':
        *va_arg(*places, PyObject **) = v;
        return 1;
    case 'S':
        return parse_object(p, v, va_arg(*places, PyObject **),
            CAPI_FLAG_BYTES, "bytes");
    case 'U':
        return parse_object(p, v, va_arg(*places, PyObject **),
            CAPI_FLAG_STR, "str");
    default:    /* is_supported has ruled it out */
        return 0;
    }
}

int capi_PyArg_VaParse(PyObject *args, const char *format, va_list places) {
    if (args == NULL || !capi_is(args, CAPI_FLAG_TUPLE)) {
        capi__PyBp_SystemError(
            "new style getargs format but argument is not a tuple");
        return 0;
    }
    if (!is_supported(format)) {
        char text[256];
        (void)snprintf(text, sizeof(text), "bad format string: %.200s",
            format);
        capi__PyBp_SystemError(text);
        return 0;
    }
    struct parser p = { .format = format };
    read_names(&p);
    int least;
    int most = count_arguments(format, &least);
    const struct tuple *tuple = (const struct tuple *)(const void *)args;
    if (tuple->size < least || tuple->size > most) {
        return wrong_count(&p, least, most, tuple->size);
    }

    va_list left;
    va_copy(left, places);
    int ok = 1;
    for (Py_ssize_t i = 0; ok && i < tuple->size; i++) {
        while (*p.format == '|') { p.format++; }
        p.index = (int)i + 1;
        ok = parse_one(&p, tuple->items[i], &left);
    }
    va_end(left);
    return ok ? 1 : wrong_argument(&p);
}

int capi_PyArg_ParseTuple(PyObject *args, const char *format, ...) {
    va_list places;
    va_start(places, format);
    int ok = capi_PyArg_VaParse(args, format, places);
    va_end(places);
    return ok;
}
