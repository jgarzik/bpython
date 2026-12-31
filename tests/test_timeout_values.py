# Every call with a timeout converts it the same way, and rejects one that
# does not fit; and OSError has the text of the C library for any errno.
import _queue
import faulthandler
import os
import select
import signal
import threading
import time

for code in range(-2, 140):
    print(code, os.strerror(code))


class Index:
    def __index__(self):
        return -5


class Real:
    def __float__(self):
        return -5.0


BAD = [
    -1, -1.0, -0.5, -1e-10, 1e30, -1e30, float("inf"), float("-inf"),
    float("nan"), 2**63 - 1, 2**63, 2**70, -2**70, 9.3e9, 9223372036.854775,
    9223372036, 9223372037, "1", None, Index(), Real(), 1j,
]

lock = threading.Lock()
lock.acquire()
rlock = threading.RLock()
poller = select.poll()
epoll = select.epoll()
queue = _queue.SimpleQueue()

CALLS = {
    "sleep": time.sleep,
    "lock": lambda v: lock.acquire(True, v),
    "lock, not blocking": lambda v: lock.acquire(False, v),
    "rlock": lambda v: rlock.acquire(True, v),
    "select": lambda v: select.select([], [], [], v),
    "poll": poller.poll,
    "epoll": epoll.poll,
    "queue": lambda v: queue.get(True, v),
    "sigtimedwait": lambda v: signal.sigtimedwait([], v),
    "faulthandler": faulthandler.dump_traceback_later,
    "setitimer": lambda v: signal.setitimer(signal.ITIMER_REAL, v),
    "setitimer interval": lambda v: signal.setitimer(
        signal.ITIMER_REAL, 0, v),
}

# These mean to wait for years, or forever.
WAITS = {
    "sleep": {9223372036.854775, 9223372036},
    "lock": {-1, -1.0, 9223372036.854775, 9223372036},
    "lock, not blocking": set(),
    "rlock": set(),
    "select": {9223372036.854775, 9223372036, None},
    "poll": {-1, -1.0, -0.5, -1e-10, None},
    "epoll": {-1, -1.0, -0.5, -1e-10, None},
    "queue": {9223372036.854775, 9223372036, None},
    "sigtimedwait": {9223372036.854775, 9223372036},
}

for name, call in CALLS.items():
    for value in BAD:
        if value in WAITS.get(name, ()):
            continue
        if name in ("poll", "epoll") and isinstance(value, Index):
            continue
        shown = type(value).__name__ if hasattr(value, "__dict__") else value
        try:
            print(name, shown, call(value))
        except Exception as e:
            print(name, shown, type(e).__name__, e)
        if name == "faulthandler":
            faulthandler.cancel_dump_traceback_later()
        if name.startswith("setitimer"):
            signal.setitimer(signal.ITIMER_REAL, 0)

# A wait is never shorter than asked, and a tiny one is not forever.
for name, call in CALLS.items():
    if name in ("rlock", "lock, not blocking", "faulthandler"):
        continue
    if name.startswith("setitimer"):
        continue
    for value in (0, 0.0, 1e-10, 0.02):
        start = time.monotonic()
        try:
            result = call(value)
        except Exception as e:
            result = type(e).__name__
        waited = time.monotonic() - start
        seconds = value / 1000 if name == "poll" else value
        print(name, value, result, seconds <= waited < seconds + 5)

lock.release()
print(lock.acquire(timeout=0), lock.acquire(timeout=0))
