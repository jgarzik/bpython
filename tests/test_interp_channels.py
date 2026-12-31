"""`_xxinterpchannels`: channels, their ends, errors and ChannelID."""

import gc
import sys
import threading
import types

import _xxinterpchannels as ch
import _xxsubinterpreters as interpreters


class SendChannel:
    def __init__(self, cid):
        self.cid = cid

    def __repr__(self):
        return f"SendChannel of {self.cid!r}"


high_level = types.ModuleType("interpreters")
high_level.SendChannel = SendChannel
sys.modules["interpreters"] = high_level


def attempt(func, *args, **kwargs):
    try:
        result = repr(func(*args, **kwargs))
    except Exception as exc:
        result = f"{type(exc).__name__}: {exc}"
    print("  ", getattr(func, "__name__", func), args, kwargs, "->", result)


print("the module")
for name in sorted(vars(ch)):
    if name == "_channel_id" or not name.startswith("_"):
        print(name, repr(getattr(ch, name).__doc__))
C = ch.ChannelID
print(C.__module__, C.__basicsize__, sorted(C.__dict__))
print(ch.ChannelNotFoundError.__mro__)
attempt(C, 1)

print("ChannelID")
a = ch.create()
b = ch.create()
print(a, repr(a), int(a), a.end, repr(a.send), repr(a.recv), a.send.end,
      repr(a.send.recv), hash(a) == hash(0), ch.list_all())
print(a == 0, a == a.send, a.send == 0, a == b, a != b, a == 0.0, a == "0",
      b == True)
for args, kwargs in [
        ((), {}), ((0,), {}), ((0, 1), {}), ((0,), {"send": True}),
        ((0,), {"recv": True}), ((0,), {"send": 1, "recv": 1}),
        ((0,), {"send": 0, "recv": 0}), ((0,), {"send": 0}), ((-1,), {}),
        ((9,), {}), ((9,), {"force": 1}), (("0",), {}), ((1 << 70,), {}),
        ((a.send,), {}), ((0,), {"x": 1}), ((1.5,), {})]:
    attempt(ch._channel_id, *args, **kwargs)

print("arguments")
attempt(ch.destroy)
attempt(ch.destroy, 5)
attempt(ch.list_interpreters, 0)
attempt(ch.list_interpreters, 7, send=False)
attempt(ch.list_interpreters, 0, 1)
attempt(ch.send, 0)
attempt(ch.send, 0, 1, 2)
attempt(ch.send, 7, 1)
attempt(ch.send, 0, 1.5)
attempt(ch.send, 0, 1 << 64)
attempt(ch.recv, 0)
attempt(ch.recv, 0, None)
attempt(ch.recv, 0, default=4)
attempt(ch.recv, 7)
attempt(ch.close, 0, 1)
attempt(ch.release)

print("values")
both = ch._channel_id(1, send=1, _resolve=1)
values = ["a\ud800", b"b\0", None, -5, a, a.recv, both]
for value in values:
    attempt(ch.send, 0, value)
attempt(ch.list_interpreters, 0, send=True)
attempt(ch.close, 0)
attempt(ch.close, 0, recv=1)
attempt(ch.close, 0, send=1, recv=1)
for value in values:
    attempt(ch.recv, 0)
attempt(ch.recv, 0)

print("closing")
ch.send(0, 1)
ch.close(0, send=True)
attempt(ch.close, 0, send=1)
attempt(ch.close, 0)
attempt(ch.send, 0, 1)
attempt(ch.list_interpreters, 0, send=True)
attempt(ch.list_interpreters, 0, send=False)
attempt(ch.recv, 0)
attempt(ch.recv, 0)
attempt(ch.close, 0, force=1)
attempt(ch.release, 0)
ch.recv(1, None)
attempt(ch.release, 1, send=True)
attempt(ch.send, 1, 1)
attempt(ch.recv, 1, 3)
attempt(ch.release, 1, send=True)
attempt(ch.recv, 1, 3)
attempt(ch.release, 1, recv=True)
attempt(ch.recv, 1, 3)
ch.destroy(1)
attempt(ch.destroy, 1)
attempt(ch.recv, b)
print(ch.list_all())
del a, values, value, both
gc.collect()
print(ch.list_all())

print("between interpreters")
d = ch.create()
x, y, z = (interpreters.create() for _ in range(3))
for i in x, y, z:
    interpreters.run_string(
        i, "import _xxinterpchannels as ch\nch.send(c, f'from {i}')",
        {"c": d, "i": int(i)})


def show():
    print(ch.list_interpreters(d, send=True),
          ch.list_interpreters(d, send=False))


show()
back = ch.create()
interpreters.run_string(
    y, "ch.send(back, repr(c)); ch.send(back, ch.recv(c)); del back",
    {"back": back})
print(ch.recv(back), ch.recv(back))
show()
interpreters.destroy(y)
attempt(ch.recv, d)
attempt(ch.recv, d)
show()
interpreters.run_string(x, "ch.release(c)")
show()
interpreters.run_string(z, "ch.close(c)")
attempt(ch.send, d, 1)
attempt(interpreters.run_string, x, "ch.send(c, 1)")
attempt(interpreters.run_string, x, "1", {
    "c": ch._channel_id(77, force=True)})
number = int(d)
del d
gc.collect()
print(number in ch.list_all())
interpreters.run_string(x, "del c")
interpreters.run_string(z, "del c")
print(number in ch.list_all())

print("many threads")
ECHO = """
import time
while True:
    value = ch.recv(ask, 0)
    if value is None:
        break
    if value:
        ch.send(answer, value * 2)
    else:
        time.sleep(0.0005)
"""
ask = ch.create()
answer = ch.create()
threads = [threading.Thread(target=interpreters.run_string, args=(
    i, ECHO, {"ask": ask, "answer": answer})) for i in (x, z)]
for thread in threads:
    thread.start()
for n in range(1, 301):
    ch.send(ask, n)
for thread in threads:
    ch.send(ask, None)
for thread in threads:
    thread.join()
got = []
while (value := ch.recv(answer, None)) is not None:
    got.append(value)
print(sorted(got) == [2 * n for n in range(1, 301)])
