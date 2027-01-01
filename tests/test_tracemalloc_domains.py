"""Exercise the tracing ABI directly, including raw address keys."""
import threading
import tracemalloc
from ctypes import c_int, c_size_t, c_uint, c_void_p, py_object, pythonapi


def bind(name, result, *args):
    func = pythonapi[name]
    func.argtypes = args
    func.restype = result
    return func


record = bind("PyTraceMalloc_Track", c_int, c_uint, c_size_t, c_size_t)
remove = bind("PyTraceMalloc_Untrack", c_int, c_uint, c_size_t)
lookup = bind("_PyTraceMalloc_GetTraceback", py_object, c_uint, c_size_t)

DOMAIN = 5
obj = object()
ptr = id(obj)


def domain_size(domain):
    snap = tracemalloc.take_snapshot().filter_traces(
        [tracemalloc.DomainFilter(True, domain)])
    return sum(t.size for t in snap.traces)


def track(size):
    assert record(DOMAIN, ptr, size) == 0


print(record(DOMAIN, ptr, 10), remove(DOMAIN, ptr), lookup(DOMAIN, ptr))
tracemalloc.start(4)
track(123)
tb = lookup(DOMAIN, ptr)
print(len(tb), tb[0][1] == track.__code__.co_firstlineno + 1)
print(domain_size(DOMAIN))

assert record(DOMAIN + 1, ptr, 7) == 0
print(domain_size(DOMAIN), domain_size(DOMAIN + 1))
track(50)
print(domain_size(DOMAIN))

assert remove(DOMAIN, ptr) == 0
assert remove(DOMAIN, ptr) == 0
print(lookup(DOMAIN, ptr), domain_size(DOMAIN))
print(domain_size(DOMAIN + 1))
print(tracemalloc.get_object_traceback(obj) is None)

# Force a resize with keys that include both 0 and 1.
for key in range(1024):
    assert record(42, key, 1) == 0
print(domain_size(42), all(lookup(42, key) for key in range(1024)))
for key in range(1024):
    assert remove(42, key) == 0
print(domain_size(42))

# Exercise the six zero-size allocations checked by test_pymem_alloc0.
for prefix in ("PyMem_Raw", "PyMem_", "PyObject_"):
    release = bind(prefix + "Free", None, c_void_p)
    for name, args in (("Malloc", (0,)), ("Calloc", (0, 0))):
        alloc = bind(prefix + name, c_void_p, *([c_size_t] * len(args)))
        block = alloc(*args)
        assert block
        release(block)


# gh-128679: stop tracing while workers add and remove traces.
def worker():
    assert record(123, 10, 1) in (0, -2)
    assert remove(123, 10) in (0, -2)


threads = [threading.Thread(target=worker) for _ in range(50)]
for t in threads:
    t.start()
tracemalloc.stop()
for t in threads:
    t.join()
print(tracemalloc.is_tracing(), lookup(123, 10))
