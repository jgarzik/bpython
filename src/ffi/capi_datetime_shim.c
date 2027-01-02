/* CPython 3.12 datetime.h. Blood supplies the type and UTC pointers. */
#include "capi.h"

struct datetime_api {
    PyObject *date, *datetime, *time, *delta, *tzinfo, *utc;
    PyObject *(*from_date)(int, int, int, PyObject *);
    PyObject *(*from_datetime)(int, int, int, int, int, int, int,
        PyObject *, PyObject *);
    PyObject *(*from_time)(int, int, int, int, PyObject *, PyObject *);
    PyObject *(*from_delta)(int, int, int, int, PyObject *);
    PyObject *(*from_zone)(PyObject *, PyObject *);
    PyObject *(*datetime_stamp)(PyObject *, PyObject *, PyObject *);
    PyObject *(*date_stamp)(PyObject *, PyObject *);
    PyObject *(*datetime_fold)(int, int, int, int, int, int, int,
        PyObject *, int, PyObject *);
    PyObject *(*time_fold)(int, int, int, int, PyObject *, int, PyObject *);
};

_Static_assert(sizeof(struct datetime_api) == 120, "PyDateTime_CAPI");

static PyObject *from_datetime(int y, int m, int d, int h, int min, int sec,
    int us, PyObject *tz, PyObject *type) {
    return capi__PyBp_DT(y, m, d, h, min, sec, us, tz, 0, type);
}

static PyObject *from_time(int h, int min, int sec, int us, PyObject *tz,
    PyObject *type) {
    return capi__PyBp_Time(h, min, sec, us, tz, 0, type);
}

static PyObject *date_stamp(PyObject *type, PyObject *args) {
    return capi__PyBp_FromTimestamp(type, args, NULL);
}

uint64_t bp_capi_datetime_table(uint64_t address) {
    struct datetime_api *api = (void *)(uintptr_t)address;
    api->from_date = capi__PyBp_Date;
    api->from_datetime = from_datetime;
    api->from_time = from_time;
    api->from_delta = capi__PyBp_Delta;
    api->from_zone = capi__PyBp_Zone;
    api->datetime_stamp = capi__PyBp_FromTimestamp;
    api->date_stamp = date_stamp;
    api->datetime_fold = capi__PyBp_DT;
    api->time_fold = capi__PyBp_Time;
    return (uintptr_t)"datetime.datetime_CAPI";
}
