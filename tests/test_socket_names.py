# The constants of _socket, and its functions that look up names and convert
# addresses and numbers. No name here needs a DNS server.
import _socket
import sys

events = []


def hook(event, args):
    if event.startswith("socket."):
        events.append((event, args))


sys.addaudithook(hook)


def show(name, *args, **kwargs):
    try:
        result = getattr(_socket, name)(*args, **kwargs)
    except Exception as e:
        result = type(e).__module__, type(e).__name__, e.args
    print(name, args, kwargs, "->", result, events)
    events.clear()


for name, value in sorted(vars(_socket).items()):
    if name == "__file__":
        continue
    if isinstance(value, (int, str)):
        print(name, repr(value))
    elif callable(value) and not isinstance(value, type):
        print(name, repr(value.__doc__), value.__text_signature__)

PROTOCOLS = (), ("tcp",), ("udp",), ("bogus",), (None,), (1,)
for name in ("http", "domain", "ssh", "nope", "", b"http", 1, "a\0b", "h\xe9"):
    for protocol in PROTOCOLS:
        show("getservbyname", name, *protocol)
for port in (80, 443, 53, 514, 1, -1, 65536, 65535, "80", 1.0, 2**40):
    for protocol in PROTOCOLS:
        show("getservbyport", port, *protocol)
for name in ("tcp", "udp", "icmp", "sctp", "gre", "nope", "", b"tcp", 1, "a\0"):
    show("getprotobyname", name)

HOSTS = (
    "localhost", "127.0.0.1", "", "<broadcast>", "255.255.255.255", "::1",
    "0x7f.1", "a\0b", "a" * 64, "a..b", b"localhost", b"a\0b",
    bytearray(b"localhost"), 1, None, "fe80::1%lo",
)
for host in HOSTS:
    show("gethostbyname", host)
    if host not in ("<broadcast>", "255.255.255.255"):
        # CPython shows an old h_errno for these.
        show("gethostbyname_ex", host)
        show("gethostbyaddr", host)

ADDRESSES = (
    ("127.0.0.1", 80), ("::1", 22), ("::1", 22, 5, 0), ("127.0.0.1", 53),
)
for flags in (0, 1, 2, 3, 8, 16, 4096, -1, 2**40):
    for address in ADDRESSES:
        show("getnameinfo", address, flags)
BAD_ADDRESSES = (
    ("localhost", 80), ("::1", 1, 2**20, 0), ("::1", 1, 0, 2**32),
    ("::1", 1, -1), ("::1", 1, 2, 3, 4), ("127.0.0.1", 1, 1),
    ("127.0.0.1", "80"), ("127.0.0.1", 70000), ("127.0.0.1", -1),
    ("127.0.0.1", 2**40), (), ("x",), 1, ["a", 1], (b"127.0.0.1", 1),
    ("a\0", 1), ("::1", 1, "x"),
)
for address in BAD_ADDRESSES:
    show("getnameinfo", address, 3)

# Not a NUL here: some builds of 3.12 reject it, others cut the text there.
PORTS = (
    None, 0, 80, "80", "http", b"http", "nope", 70000, -1, True, 1.5, "",
    2**70, "domain", "\ud800",
)
for host in (None, "localhost", "127.0.0.1", "::1", "", b"127.0.0.1", 1,
             bytearray(b"::1"), "1.2.3.4", "fe80::1%lo"):
    for port in PORTS:
        show("getaddrinfo", host, port)
HINTS = (
    dict(family=2), dict(family=10), dict(family=1), dict(family=99),
    dict(type=1), dict(type=2), dict(type=3), dict(type=9), dict(proto=6),
    dict(proto=17), dict(flags=1), dict(flags=2), dict(flags=4),
    dict(flags=1024), dict(flags=8), dict(flags=0x7FFFFFFF),
    dict(type=1, proto=17), dict(family="x"), dict(flags=2**31),
    dict(bogus=1),
)
for hints in HINTS:
    show("getaddrinfo", "localhost", 80, **hints)
    show("getaddrinfo", None, "http", **hints)
show("getaddrinfo", None, None, flags=1024)
show("getaddrinfo", "127.0.0.1", 0, flags=1024)
show("getaddrinfo", "127.0.0.1", 80, 2, 1, 6, 0)
show("getaddrinfo", "127.0.0.1", 80, 2, 1, 6, 0, 0)
show("getaddrinfo", host="127.0.0.1", port=1)
show("getaddrinfo", "127.0.0.1", host="127.0.0.1", port=1)

for name in ("lo", b"lo", "nope", 1, "", "a" * 20, "a\0"):
    show("if_nametoindex", name)
for index in (1, 0, -1, 999999, "1", 2**32, 2**64, True):
    show("if_indextoname", index)
show("if_nameindex")
show("gethostname")

for name in ("htons", "ntohs", "htonl", "ntohl"):
    for number in (0, 1, 258, 65535, 65536, 0x01020304, 2**32 - 1, 2**32,
                   2**70, -1, -2**70, True, 1.0, "1", None):
        show(name, number)

for text in ("1.2.3.4", "1.2.3", "1", "0x10.1", "010.1.1.1", "256.1.1.1", "",
             " 1.2.3.4", "1.2.3.4 ", "1.2.3.4x", "a", 1, b"1.2.3.4",
             "1.2.3.4\0", "255.255.255.255", "1.2.3.4 x", "4294967295",
             "4294967296", "1.2.65535", "1.2.65536"):
    show("inet_aton", text)
for packed in (b"abcd", b"abc", b"", "abcd", bytearray(4), 1):
    show("inet_ntoa", packed)
for family in (2, 10, 1, -1, 99, "2", 2**40):
    for text in ("1.2.3.4", "::1", "1.2.3", "", "::ffff:1.2.3.4", 1, "a\0",
                 "1::2::3", "fe80::1%lo"):
        show("inet_pton", family, text)
    for packed in (b"abcd", bytes(16), b"a" * 16, b"", 1, "abcd",
                   bytes(10) + b"\xff\xff\1\2\3\4"):
        show("inet_ntop", family, packed)

for name in ("close", "dup"):
    for fd in (9999, -1, "x", 1.0):
        show(name, fd)
for size in (0, 1, 7, 8, 9, -1, 2**31 - 25, 2**31 - 24, 2**31 - 17, 2**31 - 16,
             2**31, 2**63, "x", 2**64 - 1):
    show("CMSG_LEN", size)
    show("CMSG_SPACE", size)
for timeout in (None, 1, 0, 1.5, -1, "x", 1e30, float("nan"), float("inf"),
                True, 2**70, 1e-10, 0.1, 9e9):
    show("setdefaulttimeout", timeout)
    show("getdefaulttimeout")

for name, value in sorted(vars(_socket).items()):
    if callable(value) and not isinstance(value, type):
        if name not in ("socketpair", "gethostname", "if_nameindex",
                        "getdefaulttimeout"):
            show(name)
        show(name, 1, 2, 3, 4, 5, 6, 7)
        show(name, bogus=1)
