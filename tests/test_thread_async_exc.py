"""Thread-state C API compatibility on the calling and target threads."""

import ctypes
import threading


class First(Exception):
    pass


class Second(Exception):
    pass


set_exc = ctypes.pythonapi.PyThreadState_SetAsyncExc
set_exc.argtypes = ctypes.c_ulong, ctypes.py_object
clear = ctypes.py_object()
print("missing", set_exc(-1, First))

try:
    set_exc(threading.get_ident(), First)
    for _ in range(10000):
        pass
except First:
    print("self")


def check_worker(cancel):
    ready = threading.Event()
    proceed = threading.Event()
    events = []

    def worker():
        try:
            ready.set()
            proceed.wait()
            events.append("normal")
        except (First, Second) as exc:
            events.append(type(exc).__name__)

    thread = threading.Thread(target=worker)
    thread.start()
    ready.wait()
    try:
        print(set_exc(thread.ident, First))
        print(set_exc(thread.ident, clear if cancel else Second))
    finally:
        proceed.set()
        thread.join()
    print(events, set_exc(thread.ident, First))


check_worker(True)
check_worker(False)

ensure = ctypes.pythonapi.PyGILState_Ensure
release = ctypes.pythonapi.PyGILState_Release
release.argtypes = ctypes.c_int,
release.restype = None
outer = ensure()
inner = ensure()
release(inner)
release(outer)
print("nested", outer, inner)
