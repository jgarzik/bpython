# Messages with ancillary data: sendmsg, recvmsg, recvmsg_into and
# sendmsg_afalg of a socket.
import _socket
import array
import os
import socket
import struct
import warnings

SPACE = _socket.CMSG_SPACE(4)
RIGHTS = _socket.SOL_SOCKET, _socket.SCM_RIGHTS


class Index:
    def __index__(self):
        return 1


class Triple:
    def __len__(self):
        return 3

    def __getitem__(self, i):
        return (1, 1, b"x")[i]


def show(what, func, *args, **kwargs):
    try:
        result = func(*args, **kwargs)
    except Exception as e:
        result = f"{type(e).__name__}: {e}"
    print(what, "->", result)


def open_fds():
    return len(os.listdir("/proc/self/fd"))


def test_arguments():
    a, b = socket.socketpair()
    odd = memoryview(b"abcd")[::2]
    items = [(1, 2), 5, b"abc", "abc", (), (1, 2, 3, 4), ("a", 1, b""),
        (1, 1.5, b""), (1, 2**40, b""), (1, 1, "x"), (1, 1, 3), Triple(),
        [1, 1, b"xx"], None, (Index(), 1, b""), {1, 2, 3}, (1, 1, odd)]
    for i, item in enumerate(items):
        show(f"ancillary {i}", a.sendmsg, [b"x"], [item])
    show("ancillary", a.sendmsg, [b"x"], 5)
    show("ancillary", a.sendmsg, [b"x"], None)
    show("ancillary", a.sendmsg, [b"x"], iter([]))

    for data in 5, None, [5], ["a"], [odd], "ab", b"ab", [None], []:
        show("sendmsg", a.sendmsg, data)
    for into in (5, None, [5], ["a"], [b"ab"], [None], "a",
            [memoryview(bytearray(4))[::2]]):
        show("recvmsg_into", b.recvmsg_into, into)

    for args in (), ([], [], 0, None, 1), ([], [], "a"):
        show("sendmsg", a.sendmsg, *args)
    for args in ((), (-1,), (1, -1), (1, 2**31), (1, 2**63), (1.5,),
            (1, 1, 1, 1)):
        show("recvmsg", a.recvmsg, *args)
    for args in (), ([], -1):
        show("recvmsg_into", a.recvmsg_into, *args)


def test_data():
    a, b = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
    print(a.sendmsg([b"ab", bytearray(b"cd"), memoryview(b"e")]))
    print(b.recvmsg(3))
    a.sendmsg(iter([b"hello", b"world"]))
    parts = [bytearray(3), array.array("B", bytes(4)), bytearray(9)]
    print(b.recvmsg_into(parts), parts)
    a.sendmsg([])
    print(b.recvmsg(3))

    u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    u.bind(("127.0.0.1", 0))
    v = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    v.bind(("127.0.0.1", 0))
    print(v.sendmsg([b"to"], [], 0, u.getsockname()))
    data, ancillary, flags, sender = u.recvmsg(9)
    print(data, ancillary, flags, sender == v.getsockname())
    show("too many", lambda: v.sendmsg([b""] * 5000, [], 0, u.getsockname()))


def test_descriptors():
    a, b = socket.socketpair()
    r, w = os.pipe()
    fds = struct.pack("2i", r, w)

    def send():
        a.sendmsg([b"x"], [(*RIGHTS, fds)])

    send()
    data, [(level, kind, got)], flags, sender = b.recvmsg(1, 100)
    r2, w2 = struct.unpack("2i", got)
    os.write(w2, b"through")
    print(data, (level, kind) == RIGHTS, flags, sender, os.read(r, 9))
    os.close(r2)
    os.close(w2)

    # The kernel cuts what does not fit.
    before = open_fds()
    for size in 0, 1, 15, 16, 18, SPACE - 4, SPACE:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            send()
            data, ancillary, flags, sender = b.recvmsg(1, size)
        print(size, [(*item[:2], len(item[2])) for item in ancillary],
            flags & ~socket.MSG_CMSG_CLOEXEC,
            [str(w.message) for w in caught])
        for item in ancillary:
            for fd in array.array("i", item[2][:len(item[2]) // 4 * 4]):
                os.close(fd)
    print(open_fds() - before)


def algorithm(kind, name):
    s = socket.socket(socket.AF_ALG, socket.SOCK_SEQPACKET)
    s.bind((kind, name))
    return s


def test_algorithms():
    a = socket.socket(socket.AF_ALG, socket.SOCK_SEQPACKET)
    for kwargs in ({}, {"op": -1}, {"op": "a"}, {"op": 1.0}, {"op": 2**40},
            {"op": 1, "iv": "a"}, {"op": 1, "iv": 5}, {"zz": 1},
            {"op": 1, "assoclen": -1}, {"op": 1, "assoclen": "x"},
            {"op": 1, "assoclen": 2**40}, {"op": 1, "flags": "x"},
            {"op": True, "assoclen": True}, {"op": 1, "iv": b"x" * 4}):
        show(kwargs, a.sendmsg_afalg, **kwargs)
    show("data", a.sendmsg_afalg, 5, op=1)
    show("data", a.sendmsg_afalg, [5], op=1)
    show("data", a.sendmsg_afalg, [], 1)
    show("family", socket.socket().sendmsg_afalg)

    with algorithm("hash", "sha256") as a:
        op, address = a.accept()
        op.sendall(b"abc")
        print(address, op.recv(512).hex())

    iv = b"\1" * 16
    with algorithm("skcipher", "cbc(aes)") as a:
        a.setsockopt(socket.SOL_ALG, socket.ALG_SET_KEY, bytes(range(16)))
        op, _ = a.accept()
        print(op.sendmsg_afalg(op=socket.ALG_OP_ENCRYPT, iv=iv,
            flags=socket.MSG_MORE))
        op.sendall(b"x" * 32)
        secret = op.recv(32)
        op, _ = a.accept()
        print(secret.hex(), op.sendmsg_afalg([secret[:16], secret[16:]],
            op=socket.ALG_OP_DECRYPT, iv=iv), op.recv(32))


warnings.simplefilter("ignore", ResourceWarning)
for name, value in list(globals().items()):
    if name.startswith("test_"):
        print("----", name)
        show(name, value)
