"""Thread attachment and non-owner locks across a native call."""
import ctypes as ct
from pathlib import Path
import subprocess
import tempfile
import threading


def api(name, result, *args):
    func = ct.pythonapi[name]
    func.argtypes = args
    func.restype = result
    return func


ptr = ct.c_void_p
integer = ct.c_int
print(api("Py_IsInitialized", integer)())
state = api("PyThreadState_Get", ptr)
allocate = api("PyThread_allocate_lock", ptr)
acquire = api("PyThread_acquire_lock", integer, ptr, integer)
release = api("PyThread_release_lock", None, ptr)
free = api("PyThread_free_lock", None, ptr)

with tempfile.TemporaryDirectory() as tmp:
    src = Path(__file__).parent / "capi" / "threads_numpy.c"
    lib = str(Path(tmp) / "threads.so")
    subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-shared",
                    "-fPIC", "-o", lib, str(src)], check=True)
    probe = ct.PyDLL(lib)
    probe.wait_unlocked.argtypes = ptr,
    probe.recurse.argtypes = integer,
    print(probe.attachment())
    print(probe.recurse(8))
    try:
        probe.recurse(10000)
    except RecursionError as err:
        print(str(err))
    print(probe.recurse(8))
    lock = allocate()
    print(acquire(lock, 0), acquire(lock, 0))
    main = state()
    results = []

    def worker():
        results.append((state() != main, probe.attachment()))
        release(lock)

    thread = threading.Thread(target=worker)
    thread.start()
    print(probe.wait_unlocked(lock))
    thread.join()
    print(results, acquire(lock, 0))
    release(lock)
    print(acquire(lock, 1))
    release(lock)
    free(lock)
