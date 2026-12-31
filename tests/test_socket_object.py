# The socket object of _socket: how one is made, its arguments, options,
# timeouts, addresses, signals, and what each method says about an error.
import _socket
import gc
import os
import signal
import struct
import sys
import tempfile
import threading
import time
import warnings
from _socket import socket

LOCAL = "127.0.0.1"


class Index:
    def __index__(self):
        return 1

    def __repr__(self):
        return "Index()"


class BadBool:
    def __bool__(self):
        raise KeyError(1)

    def __repr__(self):
        return "BadBool()"


def show(what, func, *args, **kwargs):
    try:
        result = func(*args, **kwargs)
    except Exception as e:
        result = f"{type(e).__name__}: {e}"
    print(what, args, kwargs, "->", repr(result).split(" at 0x")[0])


def state(s):
    return (s.family, s.type, s.proto, s.gettimeout(), s.getblocking(),
        s.fileno() >= 0 and os.get_blocking(s.fileno()))


def test_new():
    def new(*args, **kwargs):
        s = socket(*args, **kwargs)
        try:
            return state(s)
        finally:
            s.close()

    for args in ((), (1,), (2, 2), (2, 1, 6), (2, 1, 6, None), ("a",), (1.5,),
            (1, 2, 3, 4, 5), (2**40,), (99,), (2, 99), (2, 1, 99),
            (2, 1, 0, -1), (2, 1, 0, "a"), (2, 1, 0, 999), (-1, -1, -1),
            (2, 1 | _socket.SOCK_NONBLOCK), (2, 1 | _socket.SOCK_CLOEXEC),
            (Index(), Index())):
        show("new", new, *args)
    for kwargs in ({"family": 1}, {"type": 2}, {"proto": 0}, {"zz": 1},
            {"fileno": None}, {"fileno": -5}, {"fileno": 10**6}):
        show("new", new, **kwargs)
    show("new twice", lambda: socket(1, family=1))

    blank = socket.__new__(socket)
    show("blank", repr, blank)
    show("blank", blank.recv, 5)


def test_from_descriptor():
    a = socket(_socket.AF_UNIX, _socket.SOCK_DGRAM)
    b = socket(fileno=a.fileno())
    print(state(b), b.detach() == a.fileno(), b.fileno(), b)
    b = socket(5, 6, 7, a.fileno())
    print(state(b)[:3], b.detach() == a.fileno())

    r, w = os.pipe()
    for kwargs in ({}, {"family": 1}, {"family": 1, "type": 1, "proto": 0}):
        show("pipe", lambda: socket(fileno=r, **kwargs))
    os.close(r)
    os.close(w)

    show("init again", a.__init__, 2, 1)
    print(state(a))
    show("set", setattr, a, "family", 3)
    show("del", delattr, a, "timeout")
    show("attribute", setattr, a, "x", 1)
    for name in "family", "type", "proto", "timeout":
        descr = vars(socket)[name]
        print(descr, descr.__doc__)


def test_timeouts():
    s = socket()
    for value in (None, 0, 1, 1.5, -1, "a", float("nan"), 1e30, Index(),
            1e-10, True):
        show("settimeout", s.settimeout, value)
        print(s.timeout, state(s)[3:])
    for value in 0, 1, [], "x", None, BadBool():
        show("setblocking", s.setblocking, value)
        print(state(s)[3:])

    _socket.setdefaulttimeout(2.5)
    print(state(socket()), state(socket(2, 1 | _socket.SOCK_NONBLOCK)),
        state(_socket.socketpair()[1]))
    _socket.setdefaulttimeout(None)

    x, y = _socket.socketpair()
    x.settimeout(0.05)
    start = time.monotonic()
    show("late", x.recv, 1)
    print(0.04 < time.monotonic() - start < 5)
    show("late", x.recvmsg, 1)
    show("late", x.recvfrom, 1)
    show("late", x.recv_into, bytearray(1))
    show("late", lambda: x.sendall(bytes(10**7)))
    x.setblocking(False)
    show("not now", x.recv, 1)
    show("not now", lambda: x.send(bytes(10**7)))


def test_closed():
    calls = [("_accept",), ("bind", ("", 0)), ("connect", (LOCAL, 1)),
        ("connect_ex", (LOCAL, 1)), ("getpeername",), ("getsockname",),
        ("getsockopt", 1, 2), ("setsockopt", 1, 2, 1), ("listen",),
        ("recv", 1), ("recv", 0), ("recvfrom", 1),
        ("recv_into", bytearray(1)), ("recvfrom_into", bytearray(1)),
        ("send", b""), ("sendall", b""), ("sendall", b"x"),
        ("sendto", b"", (LOCAL, 1)), ("shutdown", 1), ("fileno",),
        ("detach",), ("gettimeout",), ("recvmsg", 1), ("recvmsg_into", []),
        ("sendmsg", [b"x"]), ("settimeout", 3), ("setblocking", 1),
        ("close",)]
    for timeout in None, 1:
        s = socket()
        s.settimeout(timeout)
        s.close()
        for name, *args in calls:
            show(name, getattr(s, name), *args)


def test_arguments():
    s = socket(2, 2)
    for name in ("bind", "connect", "connect_ex", "setblocking", "settimeout",
            "shutdown"):
        method = getattr(s, name)
        for args in (), (1, 2), ("x",), ((),):
            show(name, method, *args)
        show(name, method, address=1)
    for name in ("listen", "recv", "recvfrom", "recv_into", "recvfrom_into",
            "send", "sendall", "sendto", "getsockopt", "setsockopt", "fileno",
            "detach", "getsockname"):
        s = socket(2, 2)
        method = getattr(s, name)
        for args in ((), (1, 2, 3, 4, 5), ("x",), (None,), ("x", "y"),
                ("x", "y", "z"), (b"x", "y"), (1.5,)):
            if name == "getsockname" and not args:
                continue
            if name in ("fileno", "detach") and not args:
                continue
            show(name, method, *args)
        show(name, method, zz=1)
    s = socket(2, 2)
    for size in -1, 2**62, 2**63:
        show("recv", s.recv, size, "x")
        show("recv", s.recv, size)
        show("recvfrom", s.recvfrom, size)


def test_receive():
    x, y = _socket.socketpair()
    into = bytearray(4)
    for kwargs in ({"buffer": into, "nbytes": -1},
            {"buffer": into, "nbytes": 5}, {"buffer": into, "nbytes": "a"},
            {"buffer": into, "flags": "a"}, {"nbytes": 1},
            {"buffer": b"abc"}, {"buffer": "x"}, {"buffer": 3}):
        show("recv_into", x.recv_into, **kwargs)
        show("recvfrom_into", x.recvfrom_into, **kwargs)
    show("not contiguous", lambda: x.recv_into(memoryview(into)[::2]))
    show("empty", x.recv_into, bytearray())

    y.send(b"hello world")
    print(x.recv_into(buffer=into, nbytes=3), into)
    print(x.recvfrom_into(into), into)
    print(x.recv_into(memoryview(into)[1:3]), into)
    show("peek", x.recv, 100, _socket.MSG_PEEK)
    show("rest", x.recvfrom, 100)
    show("nothing", x.recv, 0)
    show("not now", x.recv, 1, _socket.MSG_DONTWAIT)
    y.send(b"q")
    show("big", x.recv, 2**30)

    x.close()
    show("end", y.recv, 1)
    show("nobody", y.send, b"x")
    show("nobody", y.sendall, b"x")


def test_options():
    s = socket()
    for args in ((1, 2), (1, 2, 4), (1, 2, 0), (1, 2, -1), (1, 2, 1024),
            (1, 2, 1025), (1, 3), (1, 13, 8), (1, 999), (999, 1), ("a", 1),
            (1, "a"), (1, 2, "a"), (1,)):
        show("get", s.getsockopt, *args)
    for args in ((1, 2, 1), (1, 2, b"\1\0\0\0"), (1, 2, None),
            (1, 13, struct.pack("ii", 1, 5)), (1, 2, None, 4),
            (1, 2, None, "a"), (1, 2, None, -1), (1, 2, 1, 4), (1, 2, 2**31),
            (1, 2, 2**40), (1, 2, "a"), (1, 2, b""), (1, 999, 1),
            ("a", 2, 1), ("a", 2, b"x"), (1, 2), (1, 2, 1.5),
            (1, 2, bytearray(4)), (6, 1, True), (1, "x", 1.5)):
        show("set", s.setsockopt, *args)
    print(s.getsockopt(1, 2), s.getsockopt(1, 13, 8), s.getsockopt(6, 1))


def test_connection():
    server = socket()
    server.bind((LOCAL, 0))
    server.listen(-5)
    server.listen()
    address = server.getsockname()

    client = socket()
    client.connect(address)
    fd, peer = server._accept()
    print(peer == client.getsockname(), client.getpeername() == address)
    other = socket(fileno=fd)
    print(state(other), os.get_inheritable(fd))
    show("again", lambda: client.connect(address))
    show("again", lambda: client.connect_ex(address))
    client.send(b"abc")
    show("stream", other.recvfrom, 10)
    show("shutdown", client.shutdown, 9)
    show("shutdown", client.shutdown, _socket.SHUT_WR)
    show("end", other.recv, 1)
    show("no peer", socket().getpeername)
    show("in use", lambda: socket().bind(address))

    closed = socket()
    closed.bind((LOCAL, 0))
    for timeout in None, 2:
        s = socket()
        s.settimeout(timeout)
        show("refused", lambda: s.connect(closed.getsockname()))
        show("refused", lambda: s.connect_ex(closed.getsockname()))
    s = socket()
    s.settimeout(2)
    show("in time", lambda: s.connect(address))
    server.settimeout(2)
    print(server._accept()[1] == s.getsockname())
    server.settimeout(0.02)
    show("nobody", server._accept)
    server.setblocking(False)
    show("nobody", server._accept)


def test_datagrams():
    a = socket(2, 2)
    a.bind((LOCAL, 0))
    b = socket(2, 2)
    b.bind((LOCAL, 0))
    to = a.getsockname()
    print(b.sendto(b"data", to))
    data, sender = a.recvfrom(10)
    print(data, sender == b.getsockname())
    print(b.sendto(b"data", 0, to), a.recv(2))
    show("flags", lambda: b.sendto(b"data", "x", to))
    show("address", b.sendto, b"data", 5)
    show("text", lambda: b.sendto("x", to))
    print(b.sendto(b"", to), a.recvfrom(4)[0])
    show("no address", b.send, b"x")
    show("no address", b.sendall, b"x")

    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "s")
        a = socket(1, 2)
        a.bind(path)
        b = socket(1, 2)
        b.sendto(b"u", path)
        print(a.getsockname() == path, a.recvfrom(3))
        b.connect(path)
        print(b.getpeername() == path, repr(b.getsockname()))
        show("in use", lambda: socket(1, 2).bind(path))
        show("missing", b.connect, "/nonexistent/x")
        name = b"\0bpython-test-%d" % os.getpid()
        c = socket(1, 2)
        c.bind(name)
        c.sendto(b"k", path)
        print(c.getsockname() == name, a.recvfrom(3) == (b"k", name))


def test_length_of_cut_datagram():
    """With MSG_TRUNC the kernel gives the length that a datagram had. What
    CPython has after the bytes that fit is not defined."""
    a, b = _socket.socketpair(_socket.AF_UNIX, _socket.SOCK_DGRAM)
    flag = _socket.MSG_TRUNC
    for _ in range(6):
        a.send(b"0123456789")
    data = b.recv(4, flag)
    print(len(data), data[:4])
    data, sender = b.recvfrom(4, flag)
    print(len(data), data[:4], sender)
    into = bytearray(4)
    print(b.recv_into(into, 0, flag), into)
    into = bytearray(4)
    print(b.recvfrom_into(into, 0, flag), into)
    print(b.recvmsg(4, 0, flag))
    parts = [bytearray(3), bytearray(1)]
    print(b.recvmsg_into(parts, 0, flag), parts)


def test_signals():
    hits = []

    def note(*args):
        hits.append(1)

    def boom(*args):
        raise KeyError("signal")

    def recv_with(handler, timeout):
        signal.signal(signal.SIGALRM, handler)
        x.settimeout(timeout)
        signal.setitimer(signal.ITIMER_REAL, 0.02)
        return x.recv(9)

    x, y = _socket.socketpair()
    timer = threading.Timer(0.1, y.send, (b"late",))
    timer.start()
    show("goes on", lambda: recv_with(note, None))
    timer.join()
    show("raises", lambda: recv_with(boom, None))
    show("raises", lambda: recv_with(boom, 5))
    show("times out", lambda: recv_with(note, 0.1))
    print(hits)

    signal.signal(signal.SIGALRM, boom)
    x.settimeout(None)
    signal.setitimer(signal.ITIMER_REAL, 0.02)
    show("sendall", lambda: x.sendall(bytes(10**7)))
    signal.signal(signal.SIGALRM, signal.SIG_DFL)


def test_collected():
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        s = socket(2, 2)
        fd = s.fileno()
        del s
        gc.collect()
    for w in caught:
        print(str(w.message).replace(str(fd), "N"), type(w.source))
    try:
        os.fstat(fd)
    except OSError as e:
        print(e)


def test_audit():
    events = []
    listening = True

    def hook(event, args):
        if listening and event.startswith("socket."):
            events.append((event,
                [type(a).__name__ if type(a) is socket else a for a in args]))

    sys.addaudithook(hook)
    s = socket()
    show("", s.bind, (LOCAL, 0))
    show("", s.connect_ex, (LOCAL, 1))
    show("", socket(2, 2).sendto, b"", (LOCAL, 9))
    show("", socket(1, 2).sendmsg, [b""], [], 0, "/nope")
    listening = False
    print(events)


warnings.simplefilter("ignore", ResourceWarning)
for name, value in list(globals().items()):
    if name.startswith("test_"):
        print("----", name)
        value()
print(sorted(set(dir(socket)) - set(dir(object)) - {"__module__"}))
