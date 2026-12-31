"""ctypes at its limits: huge offsets, C threads, racing type creation."""
import ctypes
import gc
import signal
import sys
import threading

libc = ctypes.CDLL(None)


def attempt(fn):
    try:
        return fn()
    except Exception as exc:
        return type(exc).__name__


# A NUL would hide the rest of a library's name from the loader.
for name in ("libc.so.6\0x", b"libc.so.6\0x", "\0"):
    print(attempt(lambda: ctypes.CDLL(name)))

# Addresses wrap around like in C.
number = ctypes.c_int(3)
for offset in (0, 4, -4, sys.maxsize, -sys.maxsize - 1):
    address = ctypes.cast(ctypes.byref(number, offset), ctypes.c_void_p).value
    expected = ctypes.addressof(number) + offset
    print(offset, address == expected % 2**64)

ints = ctypes.cast((ctypes.c_int * 4)(1, 2, 3, 4),
                   ctypes.POINTER(ctypes.c_int))
top = sys.maxsize
for part in (slice(0, 4), slice(3, None, -1), slice(3, -1, -1), slice(0, 4, 3),
             slice(top, top), slice(0, -top), slice(-top, top),
             slice(0, 4, top), slice(3, -1, -top - 1), slice(None, 2)):
    print(part, attempt(lambda: ints[part]))

# A buffer whose owner gc.freeze() has moved.
data = bytearray(8)
view = memoryview(data)
gc.freeze()
ctypes.c_int.from_buffer(data).value = 5
print(view.tobytes(), data)
gc.unfreeze()

# Python code called from a C thread sees the signal mask of that thread.
THREAD_MAIN = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p)


def run_c_thread(function):
    ident = ctypes.c_ulong()
    result = ctypes.c_void_p()
    libc.pthread_create(ctypes.byref(ident), None, function, None)
    libc.pthread_join(ident, ctypes.byref(result))
    return result.value


@THREAD_MAIN
def count_blocked(_):
    return 1 + len(signal.pthread_sigmask(signal.SIG_BLOCK, []))


print(run_c_thread(count_blocked))
signal.pthread_sigmask(signal.SIG_BLOCK, [signal.SIGUSR1, signal.SIGUSR2])
print(run_c_thread(count_blocked))
signal.pthread_sigmask(signal.SIG_SETMASK, [])

# All threads get the same derived type.
split = 0
for _ in range(50):
    class Item(ctypes.Structure):
        _fields_ = [("a", ctypes.c_int)]

    made = []
    barrier = threading.Barrier(4)

    def derive():
        barrier.wait()
        made.append((ctypes.POINTER(Item), Item * 3))

    threads = [threading.Thread(target=derive) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    split += len(set(made)) != 1
print(split)
