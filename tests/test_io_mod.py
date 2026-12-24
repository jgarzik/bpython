"""Comprehensive differential tests for `_io`, `io`, and builtin `open()`."""

import _io
import io
import sys


def expect_exc(fn, *exc_types):
    try:
        fn()
    except Exception as e:
        ok = all(isinstance(e, tp) for tp in exc_types)
        return (type(e).__name__, ok, str(e))
    return ("NO_EXC", False, "")


print("=== 1. module exports & hierarchy ===")
print("DEFAULT_BUFFER_SIZE:", _io.DEFAULT_BUFFER_SIZE, io.DEFAULT_BUFFER_SIZE)
print("SEEK:", io.SEEK_SET, io.SEEK_CUR, io.SEEK_END)
print("BlockingIOError:", _io.BlockingIOError is BlockingIOError,
      io.BlockingIOError is BlockingIOError)
print("UnsupportedOperation:",
      issubclass(io.UnsupportedOperation, OSError),
      issubclass(io.UnsupportedOperation, ValueError),
      io.UnsupportedOperation.__module__)
u = io.UnsupportedOperation("nope")
print("uo inst:", isinstance(u, OSError), isinstance(u, ValueError), str(u))
print("text_encoding:", io.text_encoding(None), io.text_encoding("utf-8"),
      io.text_encoding("latin-1", 3))
print("issubclass:",
      issubclass(io.FileIO, io.RawIOBase),
      issubclass(io.FileIO, io.IOBase),
      issubclass(io.BytesIO, io.BufferedIOBase),
      issubclass(io.BufferedReader, io.BufferedIOBase),
      issubclass(io.BufferedWriter, io.BufferedIOBase),
      issubclass(io.BufferedRandom, io.BufferedIOBase),
      issubclass(io.BufferedRWPair, io.BufferedIOBase),
      issubclass(io.StringIO, io.TextIOBase),
      issubclass(io.TextIOWrapper, io.TextIOBase))


print("=== 2. _IOBase / RawIOBase subclasses ===")


class CustomRaw(io.RawIOBase):
    def __init__(self, data):
        self.data = bytearray(data)
        self.pos = 0
        self.flushed = 0

    def readable(self):
        return True

    def readinto(self, b):
        rem = len(self.data) - self.pos
        n = min(len(b), rem)
        b[:n] = self.data[self.pos:self.pos + n]
        self.pos += n
        return n

    def flush(self):
        self.flushed += 1


cr = CustomRaw(b"line1\nline2\nline3")
print("cr read(5):", cr.read(5))
print("cr readline:", cr.readline())
print("cr readlines:", cr.readlines())
print("cr closed before:", cr.closed, cr.flushed)
with cr as f:
    print("cr ctx same:", f is cr)
print("cr closed after:", cr.closed, cr.flushed)
print("cr flush closed:", expect_exc(cr.flush, ValueError)[0])

cr2 = CustomRaw(b"hello world")
print("cr2 readall:", cr2.readall())
print("cr2 seek unsup:", expect_exc(lambda: cr2.seek(0),
      io.UnsupportedOperation, OSError, ValueError)[:2])
print("cr2 fileno unsup:", expect_exc(cr2.fileno,
      io.UnsupportedOperation, OSError, ValueError)[:2])
print("cr2 _checkReadable:", cr2._checkReadable())
print("cr2 _checkWritable:", expect_exc(cr2._checkWritable,
      io.UnsupportedOperation)[:2])


print("=== 3. BytesIO ===")
b = io.BytesIO(b"hello\nworld\nlast")
print("bio init:", b.readable(), b.writable(), b.seekable(), b.isatty(),
      b.closed, b.tell())
print("bio read(5):", b.read(5), b.tell())
print("bio read1(3):", b.read1(3), b.tell())
print("bio readline:", b.readline(), b.tell())
print("bio readlines:", b.readlines())
print("bio eof:", b.read(), b.readline())
print("bio seek 0:", b.seek(0))
print("bio iter:", list(b))
b.seek(0)
buf = bytearray(5)
print("bio readinto:", b.readinto(buf), bytes(buf))
print("bio readinto bytes err:", expect_exc(lambda: b.readinto(b"123"),
      TypeError)[0])
print("bio seek -5 cur:", b.seek(-5, 1))
print("bio seek -100 end:", b.seek(-100, 2))
print("bio seek -1 set:", expect_exc(lambda: b.seek(-1, 0), ValueError)[0])
print("bio seek bad whence:", expect_exc(lambda: b.seek(0, 9), ValueError)[0])
b2 = io.BytesIO()
print("bio write:", b2.write(b"abc"), b2.tell())
b2.seek(6)
print("bio overseek write:", b2.write(b"xy"), b2.getvalue())
print("bio truncate(10):", b2.truncate(10), b2.getvalue())
print("bio truncate(4):", b2.truncate(4), b2.getvalue(), b2.tell())
b2.seek(2)
print("bio truncate():", b2.truncate(), b2.getvalue())
b2.writelines([b"1", b"23"])
print("bio writelines:", b2.getvalue())
b2.close()
print("bio closed:", b2.closed, expect_exc(b2.getvalue, ValueError)[0])


print("=== 4. StringIO ===")
s = io.StringIO("line1\nline2\nline3")
print("sio init:", s.readable(), s.writable(), s.seekable(), s.isatty(),
      s.line_buffering, s.closed, s.tell(), s.newlines)
print("sio read(5):", repr(s.read(5)), s.tell())
print("sio readline:", repr(s.readline()), repr(s.readline()))
print("sio seek 0:", s.seek(0))
print("sio iter:", list(s))
s.seek(0, 2)
print("sio seek end:", s.tell())
print("sio write unicode:", s.write("café😀"), s.getvalue())
print("sio nonzero cur:", expect_exc(lambda: s.seek(1, 1), OSError)[0])
print("sio neg pos:", expect_exc(lambda: s.seek(-1, 0), ValueError)[0])
s.seek(5)
print("sio truncate:", s.truncate(), repr(s.getvalue()))
s.seek(8)
s.write("Z")
print("sio overseek:", repr(s.getvalue()))
s.close()
print("sio closed:", s.closed, expect_exc(s.getvalue, ValueError)[0])

# StringIO newline modes
su = io.StringIO("a\r\nb\rc\n", newline=None)
print("sio univ:", repr(su.getvalue()), su.newlines)
print("sio univ lines:", su.readlines())
su_keep = io.StringIO("a\r\nb\rc\n", newline="")
print("sio univ keep:", repr(su_keep.getvalue()), su_keep.newlines)
print("sio univ keep lines:", su_keep.readlines())
scrlf = io.StringIO(newline="\r\n")
scrlf.write("x\ny\n")
print("sio crlf:", repr(scrlf.getvalue()))
scrlf.seek(0)
print("sio crlf lines:", scrlf.readlines())


print("=== 5. IncrementalNewlineDecoder ===")
nld = io.IncrementalNewlineDecoder(None, translate=True)
print("nld 1:", repr(nld.decode("a\r")), nld.newlines)
print("nld 2:", repr(nld.decode("\nb\r")), nld.newlines)
st = nld.getstate()
print("nld state:", st)
print("nld 3:", repr(nld.decode("c\n", final=True)), nld.newlines)
nld.reset()
print("nld after reset:", nld.newlines, nld.getstate())
nld.setstate(st)
print("nld restored:", repr(nld.decode("\n", final=True)), nld.newlines)

nld_nt = io.IncrementalNewlineDecoder(None, translate=False)
print("nld_nt 1:", repr(nld_nt.decode("x\r")), repr(nld_nt.decode("\ny\r")),
      repr(nld_nt.decode("", final=True)), nld_nt.newlines)


print("=== 6. BufferedReader / Writer / Random / RWPair ===")
raw_r = io.BytesIO(b"0123456789\nabcdefghij\nend")
br = io.BufferedReader(raw_r, buffer_size=6)
print("br read(4):", br.read(4), "tell:", br.tell())
print("br peek:", br.peek(1)[:4], "tell:", br.tell())
print("br read1(3):", br.read1(3), "tell:", br.tell())
print("br readline:", br.readline(), "tell:", br.tell())
print("br seek cur -2:", br.seek(-2, 1), "read(4):", br.read(4))
ba = bytearray(5)
print("br readinto:", br.readinto(ba), bytes(ba))
print("br read rest:", br.read())
detached = br.detach()
print("br detach:", detached is raw_r,
      expect_exc(lambda: br.read(1), ValueError)[0])

raw_w = io.BytesIO()
bw = io.BufferedWriter(raw_w, buffer_size=5)
print("bw write 3:", bw.write(b"abc"), "raw:", raw_w.getvalue(), "tell:",
      bw.tell())
print("bw write 4:", bw.write(b"defg"), "raw:", raw_w.getvalue(), "tell:",
      bw.tell())
bw.flush()
print("bw flushed:", raw_w.getvalue(), "tell:", bw.tell())
bw.close()
print("bw closed:", bw.closed, raw_w.closed)

raw_rw = io.BytesIO(b"abcdefghij")
rnd = io.BufferedRandom(raw_rw, buffer_size=4)
print("rnd read(3):", rnd.read(3), "tell:", rnd.tell())
print("rnd write(2):", rnd.write(b"XY"), "tell:", rnd.tell())
rnd.seek(0)
print("rnd full:", rnd.read())
rnd.seek(5)
print("rnd truncate:", rnd.truncate(), "tell:", rnd.tell())
rnd.seek(0)
print("rnd after trunc:", rnd.read())

r_in = io.BytesIO(b"from-reader\nline2")
w_out = io.BytesIO()
pair = io.BufferedRWPair(r_in, w_out, 4)
print("rwp:", pair.readable(), pair.writable(), pair.readline(),
      pair.write(b"hello"))
pair.flush()
print("rwp out:", w_out.getvalue())
pair.close()
print("rwp closed:", pair.closed, r_in.closed, w_out.closed)


print("=== 7. TextIOWrapper ===")
# Multi-byte UTF-8 split across tiny chunk boundary!
utf8_sample = "héllo € world 😀!\r\nsecond\rthird\n"
tbuf = io.BytesIO(utf8_sample.encode("utf-8"))
tw = io.TextIOWrapper(tbuf, encoding="utf-8", newline=None)
tw._CHUNK_SIZE = 3
print("tw props:", tw.encoding, tw.errors, tw.line_buffering,
      tw.write_through, tw.readable(), tw.writable(), tw.seekable())
l1 = tw.readline()
p1 = tw.tell()
l2 = tw.readline()
l3 = tw.readline()
print("tw lines:", repr(l1), repr(l2), repr(l3), "newlines:", tw.newlines)
print("tw seek back:", tw.seek(p1), repr(tw.readline()))
tw.seek(0)
print("tw read(7):", repr(tw.read(7)), "rest:", repr(tw.read()))

# Encodings: utf-8-sig, utf-16, utf-32, latin-1, ascii + error handlers
for enc in ("utf-8-sig", "utf-16", "utf-16-le", "utf-16-be", "utf-32"):
    mb = io.BytesIO()
    t = io.TextIOWrapper(mb, encoding=enc)
    t.write("héllo ")
    t.write("😀\n")
    t.flush()
    mb.seek(0)
    t2 = io.TextIOWrapper(mb, encoding=enc)
    t2._CHUNK_SIZE = 3
    got = t2.read()
    print(f"enc {enc}:", got == "héllo 😀\n", repr(got))

# Error handlers
eb = io.BytesIO(b"ok\xffbad")
te = io.TextIOWrapper(eb, encoding="utf-8", errors="replace")
print("err replace:", repr(te.read()))
eb.seek(0)
te2 = io.TextIOWrapper(eb, encoding="utf-8", errors="ignore")
print("err ignore:", repr(te2.read()))

# Newline output translation + write_through / line_buffering
wb = io.BytesIO()
tw_w = io.TextIOWrapper(wb, encoding="utf-8", newline="\r\n",
                        line_buffering=True)
tw_w.write("no-nl")
print("line_buf before nl:", wb.getvalue())
tw_w.write("\n")
print("line_buf after nl:", wb.getvalue())
tw_w.reconfigure(newline="\r", errors="replace")
tw_w.write("z\n")
print("reconfigured:", wb.getvalue(), tw_w.errors)
d_buf = tw_w.detach()
print("tw detach:", d_buf is wb, expect_exc(lambda: tw_w.write("x"),
      ValueError)[0])


print("=== 8. FileIO & builtin open() ===")
base_path = "/tmp/bpython_test_io_mod_data.txt"
bin_path = "/tmp/bpython_test_io_mod_bin.dat"


class MyPath:
    def __init__(self, p):
        self._p = p

    def __fspath__(self):
        return self._p


# Write, read, append, r+, w+, a+
with open(MyPath(base_path), "w", encoding="utf-8") as f:
    print("open w:", type(f).__name__, f.mode, f.encoding, f.writable(),
          f.readable())
    print("hello", "world", file=f)
    f.write("café\n")
print("after with closed:", f.closed)

with open(base_path, "r", encoding="utf-8") as f:
    print("open r:", type(f).__name__, f.mode, list(f))
    f.seek(0)
    print("open r read:", repr(f.read()))
    print("open r write err:", expect_exc(lambda: f.write("x"),
          io.UnsupportedOperation, OSError, ValueError)[:2])

with open(base_path, "a+", encoding="utf-8") as f:
    p_end = f.tell()
    f.write("appended\n")
    f.seek(0)
    content = f.read()
    print("open a+:", p_end > 0, content.endswith("appended\n"),
          len(content.splitlines()))

# Binary modes + unbuffered FileIO + open_code
with open(bin_path, "wb", buffering=0) as f:
    print("open wb0:", type(f).__name__, f.mode, f.closefd)
    f.write(b"\x00\x01\x02hello\nworld")

with open(bin_path, "rb", buffering=4) as f:
    print("open rb:", type(f).__name__, f.read(3), f.readline(), f.read())

with _io.open_code(bin_path) as f:
    print("open_code:", f.read())

with open(bin_path, "r+b") as f:
    print("open r+b:", type(f).__name__)
    f.seek(3)
    f.write(b"HELLO")
    f.seek(0)
    print("r+b content:", f.read())
    f.truncate(8)
    f.seek(0)
    print("r+b trunc:", f.read())

# Exclusive creation 'x': verify FileExistsError on existing file
print("open x exists:", expect_exc(lambda: open(bin_path, "x"),
      FileExistsError, OSError)[:2])

# FileNotFoundError & IsADirectoryError
print("open missing:", expect_exc(
    lambda: open("/tmp/bpython_definitely_missing_xyz_98765.txt", "r"),
    FileNotFoundError, OSError)[:2])
print("open dir:", expect_exc(lambda: open("/tmp", "r"),
      IsADirectoryError, OSError)[:2])

# Invalid open() arguments
print("bad mode:", expect_exc(lambda: open(bin_path, "rw"), ValueError)[0])
print("bad tb:", expect_exc(lambda: open(bin_path, "rtb"), ValueError)[0])
print("bin enc:", expect_exc(
    lambda: open(bin_path, "rb", encoding="utf-8"), ValueError)[0])
print("unbuf text:", expect_exc(
    lambda: open(base_path, "r", buffering=0), ValueError)[0])
print("closefd name:", expect_exc(
    lambda: open(base_path, "r", closefd=False), ValueError)[0])

# FileIO wrapping raw fd with closefd=False
fio = io.FileIO(bin_path, "rb")
fd = fio.fileno()
fio2 = io.FileIO(fd, "rb", closefd=False)
print("fd wrap:", fio2.closefd, fio2.read(4))
fio2.close()
print("fd wrap closed:", fio2.closed, fio.closed, fio.read(4))
fio.close()

print("ALL DONE")
