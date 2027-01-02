/* Check the public variadic ABI without relying on ctypes vararg promotion. */
#include <stdarg.h>
#include <stddef.h>
#include <stdint.h>

typedef struct _object PyObject;
extern PyObject *PyUnicode_FromFormatV(const char *, va_list);
extern PyObject *PyUnicode_FromFormat(const char *, ...);
extern PyObject *PyErr_Format(PyObject *, const char *, ...);
extern int PyErr_WarnFormat(PyObject *, ptrdiff_t, const char *, ...);
extern int PyErr_WarnEx(PyObject *, const char *, ptrdiff_t);

static PyObject *via_list(const char *fmt, ...) {
    va_list args;
    va_start(args, fmt);
    PyObject *text = PyUnicode_FromFormatV(fmt, args);
    va_end(args);
    return text;
}

PyObject *integers(void) {
    return via_list("%08d %i %u %.5o %x %X %ld %llu %zd %td %ju %p %%",
                    -42, 17, 42u, 9u, 63u, 31u, -3L, ~0ULL, (ptrdiff_t)-9,
                    (ptrdiff_t)-2, (uintmax_t)123, (void *)(uintptr_t)42);
}

PyObject *fields(PyObject *text, PyObject *obj) {
    return PyUnicode_FromFormat(
        "%c %U %*.*S %A %R %V %V %ls %.2s %s",
        0x1f984, text, -6, 3, obj, text, obj, text, "unused", (PyObject *)0,
        "other", L"wide", "\xc3\xa9!", "\xff");
}

PyObject *problem(PyObject *exc, PyObject *obj) {
    return PyErr_Format(exc, "unexpected %R at %zd", obj, (ptrdiff_t)4);
}

int notices(PyObject *category) {
    if (PyErr_WarnEx(NULL, "plain", 1) < 0) return -1;
    return PyErr_WarnFormat(category, 1, "item %d", 5);
}

PyObject *invalid(int which) {
    if (which == 0) return via_list("%q");
    if (which == 1) return via_list("%c", -1);
    if (which == 2) return via_list("\xc3\xa9");
    return via_list("%100000000000000000000000d", 1);
}

PyObject *precision(PyObject *text) {
    /* Precision on %s is a read limit, even without a trailing NUL. */
    const char chars[] = {'x', 'y'};
    return via_list("%.2s|%.1s|%4.1U|%05.3d|%-05d|%.2lV|%c",
                    chars, "\xc3\xa9", text, -7, -9, (PyObject *)0, L"abc", 0);
}
