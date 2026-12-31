/* The clocks of the C API (Python/pytime.c). None of them needs the
 * interpreter. */
#define _GNU_SOURCE

#include "capi.h"

#include <time.h>

#define NS_PER_SECOND INT64_C(1000000000)

static _PyTime_t in_ns(const struct timespec *ts) {
    return (int64_t)ts->tv_sec * NS_PER_SECOND + ts->tv_nsec;
}

/* The clocks here always exist, so nothing can fail. */
static int read_clock(clockid_t id, const char *name, int monotonic,
    _PyTime_t *now, _Py_clock_info_t *info) {
    struct timespec ts;
    (void)clock_gettime(id, &ts);
    *now = in_ns(&ts);
    if (info != NULL) {
        (void)clock_getres(id, &ts);
        *info = (_Py_clock_info_t){ name, monotonic, !monotonic,
            (double)ts.tv_sec + (double)ts.tv_nsec * 1e-9 };
    }
    return 0;
}

int capi__PyTime_GetMonotonicClockWithInfo(_PyTime_t *now,
    _Py_clock_info_t *info) {
    return read_clock(CLOCK_MONOTONIC, "clock_gettime(CLOCK_MONOTONIC)", 1,
        now, info);
}

int capi__PyTime_GetSystemClockWithInfo(_PyTime_t *now,
    _Py_clock_info_t *info) {
    return read_clock(CLOCK_REALTIME, "clock_gettime(CLOCK_REALTIME)", 0,
        now, info);
}

int capi__PyTime_GetPerfCounterWithInfo(_PyTime_t *now,
    _Py_clock_info_t *info) {
    return capi__PyTime_GetMonotonicClockWithInfo(now, info);
}

_PyTime_t capi__PyTime_GetMonotonicClock(void) {
    _PyTime_t now;
    (void)capi__PyTime_GetMonotonicClockWithInfo(&now, NULL);
    return now;
}

_PyTime_t capi__PyTime_GetSystemClock(void) {
    _PyTime_t now;
    (void)capi__PyTime_GetSystemClockWithInfo(&now, NULL);
    return now;
}

_PyTime_t capi__PyTime_GetPerfCounter(void) {
    return capi__PyTime_GetMonotonicClock();
}

/* Whole seconds are exact. */
double capi__PyTime_AsSecondsDouble(_PyTime_t t) {
    if (t % NS_PER_SECOND == 0) { return (double)(t / NS_PER_SECOND); }
    return (double)t / 1e9;
}
