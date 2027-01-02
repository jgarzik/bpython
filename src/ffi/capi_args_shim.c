/* Argument parsing of the C API: the functions with a format string and a
 * variable number of places for the results. */
#include "capi.h"

#include <limits.h>
#include <stdio.h>
#include <string.h>

typedef int (*converter)(PyObject *, void *);

struct cleanup {
    converter undo;
    void *out;
};

/* What the errors of one call say about the function. */
struct parser {
    const char *format;     /* what is left of it */
    const char *function;   /* the name behind ':', or NULL */
    const char *message;    /* the text behind ';', or NULL */
    int index;              /* number of the current argument, from 1 */
    char error[256];
    struct cleanup *cleanup;
    size_t used;
};

/* Validate the format before using any destinations. A group consumes
 * one Python argument but can have several C destinations. */
static int count_arguments(const char *fmt, int *least, int *most, int sized) {
    int count = 0, depth = 0;
    *least = *most = -1;
    while (*fmt && *fmt != ':' && *fmt != ';') {
        char c = *fmt++;
        if (c == '|' && !depth && *least < 0) {
            *least = count;
        } else if (c == '$' && !depth && *most < 0) {
            *most = count;
        } else if (c == '(') {
            if (!depth++) count++;
            if (depth > 30) return -1;
        } else if (c == ')') {
            if (--depth < 0) return -1;
        } else if (strchr("szyilLnOSUpfdDkKI", c)) {
            if (c == 'O' && (*fmt == '&' || *fmt == '!')) fmt++;
            if (strchr("szy", c) && *fmt == '#' && sized) fmt++;
            if (!depth) count++;
        } else {
            return -1;
        }
    }
    if (depth) return -1;
    if (*least < 0) *least = count;
    if (*most < 0) *most = count;
    return *least <= *most ? count : -1;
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

static int parse_text(struct parser *p, PyObject *v, va_list *ap, char c) {
    const char **out = va_arg(*ap, const char **);
    Py_ssize_t *len = NULL;
    if (*p->format == '#') {
        p->format++;
        len = va_arg(*ap, Py_ssize_t *);
    }
    if (!v) return 1;
    if (c == 'z' && v == capi_none) {
        *out = NULL;
        if (len) *len = 0;
        return 1;
    }
    if ((c == 'y' || len) && capi_is(v, CAPI_FLAG_BYTES)) {
        return capi_PyBytes_AsStringAndSize(v, (char **)out, len) == 0;
    }
    if (c == 'y') return must_be(p, "read-only bytes-like object", v);
    if (!capi_is(v, CAPI_FLAG_STR)) {
        return must_be(p, c == 'z' ? "str or None" : "str", v);
    }
    Py_ssize_t size;
    const char *text = capi_PyUnicode_AsUTF8AndSize(v, &size);
    if (text == NULL) return 0;
    if (!len && strlen(text) != (size_t)size) {
        capi__PyBp_ValueError("embedded null character");
        return 0;
    }
    if (len) *len = size;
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

static int parse_one(struct parser *, PyObject *, va_list *);

static int parse_group(struct parser *p, PyObject *v, va_list *ap) {
    Py_ssize_t n = v ? capi_PySequence_Size(v) : 0;
    if (n < 0) return 0;
    Py_ssize_t i = 0;
    while (*p->format != ')') {
        if (v && i == n) return must_be(p, "a longer sequence", v);
        PyObject *item = v ? capi_PySequence_GetItem(v, i) : NULL;
        if (v && !item) return 0;
        int ok = parse_one(p, item, ap);
        capi_Py_DecRef(item);
        if (!ok) return 0;
        i++;
    }
    p->format++;
    return !v || n == i || must_be(p, "a shorter sequence", v);
}

/* The mask conversions use the low bits without a sign or range check. */
static int parse_mask(PyObject *v, void *out, char c) {
    PyObject *mask = capi_PyLong_FromUnsignedLong(UINT64_MAX);
    if (!mask) return 0;
    PyObject *index = capi_PyNumber_Index(v);
    PyObject *low = index ? capi_PyNumber_And(index, mask) : NULL;
    capi_Py_DecRef(index);
    capi_Py_DecRef(mask);
    if (!low) return 0;
    uint64_t value = capi_PyLong_AsUnsignedLong(low);
    capi_Py_DecRef(low);
    if (c == 'I') *(unsigned int *)out = (unsigned int)value;
    if (c == 'k') *(unsigned long *)out = (unsigned long)value;
    if (c == 'K') *(unsigned long long *)out = value;
    return !capi_PyErr_Occurred();
}

/* A NULL value skips the destinations of an absent optional argument. */
static int parse_one(struct parser *p, PyObject *v, va_list *ap) {
    char c = *p->format++;
    if (c == '(') return parse_group(p, v, ap);
    if (c == 's' || c == 'z' || c == 'y') return parse_text(p, v, ap, c);
    if (c == 'O' && *p->format == '&') {
        p->format++;
        converter convert = va_arg(*ap, converter);
        void *out = va_arg(*ap, void *);
        if (!v) return 1;
        int result = convert(v, out);
        if (result == 0x20000) {  /* Py_CLEANUP_SUPPORTED */
            p->cleanup[p->used++] = (struct cleanup){convert, out};
        }
        if (!result) strcpy(p->error, "conversion failed");
        return result != 0;
    }
    if (c == 'O' && *p->format == '!') {
        p->format++;
        PyTypeObject *tp = va_arg(*ap, PyTypeObject *);
        if (v && v->type != tp &&
            !capi_PyType_IsSubtype(&v->type->head, &tp->head)) {
            return must_be(p, tp->name, v);
        }
    }
    void *out = va_arg(*ap, void *);
    if (!v) return 1;
    switch (c) {
    case 'i': return parse_int(v, out);
    case 'l': return parse_long(v, out);
    case 'L': *(long long *)out = capi_PyLong_AsLongLong(v); break;
    case 'n': {
        PyObject *index = capi_PyNumber_Index(v);
        if (!index) return 0;
        *(Py_ssize_t *)out = capi_PyLong_AsSsize_t(index);
        capi_Py_DecRef(index);
        break;
    }
    case 'I': return parse_mask(v, out, c);
    case 'k': case 'K':
        if (!capi_is(v, CAPI_FLAG_LONG)) return must_be(p, "int", v);
        return parse_mask(v, out, c);
    case 'p': *(int *)out = capi_PyObject_IsTrue(v); break;
    case 'f': *(float *)out = (float)capi_PyFloat_AsDouble(v); break;
    case 'd': *(double *)out = capi_PyFloat_AsDouble(v); break;
    case 'D': *(Py_complex *)out = capi_PyComplex_AsCComplex(v); break;
    case 'O': *(PyObject **)out = v; return 1;
    case 'S': return parse_object(p, v, out, CAPI_FLAG_BYTES, "bytes");
    case 'U': return parse_object(p, v, out, CAPI_FLAG_STR, "str");
    default: return 0;
    }
    return !capi_PyErr_Occurred();
}

static int parse(PyObject *args, PyObject *kw, const char *format,
    char **names, va_list places, int sized) {
    if (args == NULL || !capi_is(args, CAPI_FLAG_TUPLE)) {
        capi__PyBp_SystemError(
            "new style getargs format but argument is not a tuple");
        return 0;
    }
    int least, most;
    int count = count_arguments(format, &least, &most, sized);
    if (count < 0 || (!names && most != count)) {
        char text[256];
        snprintf(text, sizeof(text), "bad format string: %.200s", format);
        capi__PyBp_SystemError(text);
        return 0;
    }
    struct parser p = { .format = format };
    read_names(&p);
    const struct tuple *tuple = (const void *)args;
    PyObject *const *values = tuple->items;
    PyObject **ordered = NULL;
    Py_ssize_t n = tuple->size;
    if (names) {
        int i = 0;
        while (names[i]) i++;
        if (i != count) {
            capi__PyBp_SystemError("keyword list and format disagree");
            return 0;
        }
        struct capi_parser parser = { .function = p.function,
            .keywords = (const char *const *)names };
        ordered = capi_PyMem_Calloc((size_t)count, sizeof(*ordered));
        if (!ordered) goto no_memory;
        values = capi__PyArg_UnpackKeywords(values, n, kw, NULL, &parser,
            least, most, 0, ordered);
        if (!values) {
            capi_PyMem_Free(ordered);
            return 0;
        }
        if (values == ordered) n = count;
    } else if (n < least || n > most) {
        return wrong_count(&p, least, most, n);
    }

    if (strchr(format, '&')) {
        p.cleanup = capi_PyMem_Calloc(strlen(format), sizeof(*p.cleanup));
        if (!p.cleanup) goto no_memory;
    }
    va_list left;
    va_copy(left, places);
    int ok = 1;
    for (Py_ssize_t i = 0; ok && i < n; i++) {
        while (*p.format == '|' || *p.format == '$') p.format++;
        p.index = (int)i + 1;
        ok = parse_one(&p, values[i], &left);
    }
    va_end(left);
    if (!ok) {
        wrong_argument(&p);
        for (size_t i = 0; i < p.used; i++) {
            p.cleanup[i].undo(NULL, p.cleanup[i].out);
        }
    }
    capi_PyMem_Free(p.cleanup);
    capi_PyMem_Free(ordered);
    return ok;

no_memory:
    capi_PyMem_Free(ordered);
    capi__PyBp_SystemError("cannot allocate argument storage");
    return 0;
}

int capi_PyArg_VaParse(PyObject *args, const char *format, va_list places) {
    return parse(args, NULL, format, NULL, places, 0);
}

int capi_PyArg_ParseTuple(PyObject *args, const char *format, ...) {
    va_list ap;
    va_start(ap, format);
    int ok = parse(args, NULL, format, NULL, ap, 0);
    va_end(ap);
    return ok;
}

int capi__PyArg_ParseTuple_SizeT(PyObject *args, const char *format, ...) {
    va_list ap;
    va_start(ap, format);
    int ok = parse(args, NULL, format, NULL, ap, 1);
    va_end(ap);
    return ok;
}

int capi_PyArg_ParseTupleAndKeywords(PyObject *args, PyObject *kw,
    const char *format, char **names, ...) {
    va_list ap;
    va_start(ap, names);
    int ok = parse(args, kw, format, names, ap, 0);
    va_end(ap);
    return ok;
}

int capi__PyArg_ParseTupleAndKeywords_SizeT(PyObject *args, PyObject *kw,
    const char *format, char **names, ...) {
    va_list ap;
    va_start(ap, names);
    int ok = parse(args, kw, format, names, ap, 1);
    va_end(ap);
    return ok;
}

int capi__PyArg_VaParseTupleAndKeywords_SizeT(PyObject *args, PyObject *kw,
    const char *format, char **names, va_list ap) {
    return parse(args, kw, format, names, ap, 1);
}

int capi_PyArg_UnpackTuple(PyObject *args, const char *name, Py_ssize_t least,
    Py_ssize_t most, ...) {
    if (!args || !capi_is(args, CAPI_FLAG_TUPLE)) {
        capi__PyBp_SystemError(
            "PyArg_UnpackTuple() argument list is not a tuple");
        return 0;
    }
    const struct tuple *tuple = (const void *)args;
    if (!capi__PyArg_CheckPositional(name, tuple->size, least, most)) return 0;
    va_list ap;
    va_start(ap, most);
    for (Py_ssize_t i = 0; i < tuple->size; i++) {
        *va_arg(ap, PyObject **) = tuple->items[i];
    }
    va_end(ap);
    return 1;
}

/* ---- building values --------------------------------------------------- */

struct builder {
    const char *format;
    int sized;
};

static PyObject *owned(PyObject *v) {
    capi_Py_IncRef(v);
    return v;
}

static PyObject *bad_format(void) {
    capi__PyBp_SystemError("bad format char passed to Py_BuildValue");
    return NULL;
}

static PyObject *build_text(struct builder *b, va_list *ap, char c) {
    const char *text = va_arg(*ap, const char *);
    Py_ssize_t size = -1;
    if (*b->format == '#') {
        if (!b->sized) {
            capi__PyBp_SystemError(
                "PY_SSIZE_T_CLEAN macro must be defined for '#' formats");
            return NULL;
        }
        b->format++;
        size = va_arg(*ap, Py_ssize_t);
    }
    if (!text) return owned(capi_none);
    if (size < 0) size = (Py_ssize_t)strlen(text);
    if (c == 'y') return capi_PyBytes_FromStringAndSize(text, size);
    return capi_PyUnicode_FromStringAndSize(text, size);
}

static PyObject *build_group(struct builder *, va_list *, char, int);

static PyObject *build_item(struct builder *b, va_list *ap, int depth) {
    char c = *b->format++;
    switch (c) {
    case '(': return build_group(b, ap, ')', depth + 1);
    case '[': return build_group(b, ap, ']', depth + 1);
    case '{': return build_group(b, ap, '}', depth + 1);
    case 'b': case 'B': case 'h': case 'H': case 'i':
        return capi_PyLong_FromLong(va_arg(*ap, int));
    case 'I': return capi_PyLong_FromUnsignedLong(va_arg(*ap, unsigned int));
    case 'n': return capi_PyLong_FromSsize_t(va_arg(*ap, Py_ssize_t));
    case 'l': return capi_PyLong_FromLong(va_arg(*ap, long));
    case 'k': return capi_PyLong_FromUnsignedLong(va_arg(*ap, unsigned long));
    case 'L': return capi_PyLong_FromLongLong(va_arg(*ap, long long));
    case 'K':
        return capi_PyLong_FromUnsignedLongLong(
            va_arg(*ap, unsigned long long));
    case 'f': case 'd': return capi_PyFloat_FromDouble(va_arg(*ap, double));
    case 'D': {
        Py_complex *z = va_arg(*ap, Py_complex *);
        return capi_PyComplex_FromDoubles(z->real, z->imag);
    }
    case 'c': {
        char byte = (char)va_arg(*ap, int);
        return capi_PyBytes_FromStringAndSize(&byte, 1);
    }
    case 'C': {
        uint32_t code = (uint32_t)va_arg(*ap, int);
        return capi_PyUnicode_FromKindAndData(4, &code, 1);
    }
    case 'y': case 's': case 'z': case 'U': return build_text(b, ap, c);
    case 'N': case 'S': case 'O': {
        if (*b->format == '&') {
            b->format++;
            PyObject *(*convert)(void *) = va_arg(*ap, PyObject *(*)(void *));
            return convert(va_arg(*ap, void *));
        }
        PyObject *v = va_arg(*ap, PyObject *);
        if (!v && !capi_PyErr_Occurred()) {
            capi__PyBp_SystemError("NULL object passed to Py_BuildValue");
        }
        return c == 'N' ? v : owned(v);
    }
    default: return bad_format();
    }
}

static PyObject *build_group(struct builder *b, va_list *ap, char end,
    int depth) {
    if (depth > 64) return bad_format();
    PyObject *out = end == '}' ? capi_PyDict_New() : capi_PyList_New(0);
    if (!out) return NULL;
    PyObject *key = NULL;
    while (1) {
        b->format += strspn(b->format, " \t,:");
        if (*b->format == end) break;
        if (!*b->format) {
            bad_format();
            goto failed;
        }
        PyObject *item = build_item(b, ap, depth);
        if (!item) goto failed;
        if (end == '}' && !key) {
            key = item;
            continue;
        }
        int rc = key ? capi_PyDict_SetItem(out, key, item)
                     : capi_PyList_Append(out, item);
        capi_Py_DecRef(key);
        key = NULL;
        capi_Py_DecRef(item);
        if (rc < 0) goto failed;
    }
    if (key) {
        bad_format();
        goto failed;
    }
    if (end) b->format++;
    if (end == ']' || end == '}') return out;
    PyObject *result;
    if (!end && !capi_PyList_Size(out)) {
        result = owned(capi_none);
    } else if (!end && capi_PyList_Size(out) == 1) {
        result = capi_PySequence_GetItem(out, 0);
    } else {
        result = capi_PyList_AsTuple(out);
    }
    capi_Py_DecRef(out);
    return result;

failed:
    capi_Py_DecRef(key);
    capi_Py_DecRef(out);
    return NULL;
}

PyObject *capi_Py_BuildValue(const char *format, ...) {
    va_list ap;
    va_start(ap, format);
    struct builder b = {format, 0};
    PyObject *v = build_group(&b, &ap, 0, 0);
    va_end(ap);
    return v;
}

PyObject *capi__Py_BuildValue_SizeT(const char *format, ...) {
    va_list ap;
    va_start(ap, format);
    struct builder b = {format, 1};
    PyObject *v = build_group(&b, &ap, 0, 0);
    va_end(ap);
    return v;
}

/* ---- calls ------------------------------------------------------------- */

static PyObject *call_format(PyObject *fn, const char *format, va_list *ap,
    int sized) {
    if (!format || !*format) return capi_PyObject_CallNoArgs(fn);
    struct builder b = {format, sized};
    PyObject *args = build_group(&b, ap, 0, 0);
    if (!args) return NULL;
    /* A single tuple supplies all arguments to these legacy call APIs. */
    PyObject *v = capi_is(args, CAPI_FLAG_TUPLE)
        ? capi_PyObject_CallObject(fn, args)
        : capi_PyObject_Vectorcall(fn, &args, 1, NULL);
    capi_Py_DecRef(args);
    return v;
}

PyObject *capi__PyObject_CallFunction_SizeT(PyObject *fn,
    const char *format, ...) {
    va_list ap;
    va_start(ap, format);
    PyObject *v = call_format(fn, format, &ap, 1);
    va_end(ap);
    return v;
}

static PyObject *call_method(PyObject *v, const char *name,
    const char *format, va_list *ap, int sized) {
    PyObject *fn = capi_PyObject_GetAttrString(v, name);
    if (!fn) return NULL;
    PyObject *result = call_format(fn, format, ap, sized);
    capi_Py_DecRef(fn);
    return result;
}

PyObject *capi__PyObject_CallMethod_SizeT(PyObject *v, const char *name,
    const char *format, ...) {
    va_list ap;
    va_start(ap, format);
    PyObject *result = call_method(v, name, format, &ap, 1);
    va_end(ap);
    return result;
}

PyObject *capi_PyObject_CallMethod(PyObject *v, const char *name,
    const char *format, ...) {
    va_list ap;
    va_start(ap, format);
    PyObject *result = call_method(v, name, format, &ap, 0);
    va_end(ap);
    return result;
}

static PyObject *call_objects(PyObject *fn, va_list values) {
    PyObject *local[8];
    size_t n = 0;
    va_list ap;
    va_copy(ap, values);
    while (va_arg(ap, PyObject *)) n++;
    va_end(ap);
    PyObject **args = n <= 8 ? local : capi_PyMem_Calloc(n, sizeof(*args));
    if (!args) {
        capi__PyBp_SystemError("cannot allocate argument storage");
        return NULL;
    }
    va_copy(ap, values);
    for (size_t i = 0; i < n; i++) args[i] = va_arg(ap, PyObject *);
    va_end(ap);
    PyObject *result = capi_PyObject_Vectorcall(fn, args, n, NULL);
    if (args != local) capi_PyMem_Free(args);
    return result;
}

PyObject *capi_PyObject_CallFunctionObjArgs(PyObject *fn, ...) {
    va_list ap;
    va_start(ap, fn);
    PyObject *result = call_objects(fn, ap);
    va_end(ap);
    return result;
}

PyObject *capi_PyObject_CallMethodObjArgs(PyObject *v, PyObject *name, ...) {
    PyObject *fn = capi_PyObject_GetAttr(v, name);
    if (!fn) return NULL;
    va_list ap;
    va_start(ap, name);
    PyObject *result = call_objects(fn, ap);
    va_end(ap);
    capi_Py_DecRef(fn);
    return result;
}
