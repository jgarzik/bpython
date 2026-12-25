# Regression tests for bugs caught during the Milestone 1 fresh-eyes review.
import gc
import io
import _functools
import _io
import posix
import sys
import time
import types
import _weakref

# 1. Complex formatting (was formatting 0.00+0.00j due to placeholder stubs).
print("complex fmt:", format(3 + 4j, ".2f"), f"{-1.5+2.25j:+.1f}")

# 2. float.fromhex huge exponent (signed i64 overflow).
try:
    float.fromhex("0x1p10000000000000000000")
except OverflowError:
    print("fromhex huge pos: OverflowError")
print("fromhex huge neg:", float.fromhex("0x1p-10000000000000000000"))

# 3. bytes/bytearray padding with -2**63 (signed i64 underflow).
print("bytes pad min:", b"abc".ljust(-(2**63)), b"abc".rjust(-(2**63)),
      b"abc".center(-(2**63)), b"abc".zfill(-(2**63)))
print("ba pad min:", bytearray(b"abc").ljust(-(2**63)),
      bytearray(b"abc").zfill(-(2**63)))

# 4. lru_cache(typed=True) with heap class instances (was missing newref on tp).
class Point:
    def __init__(self, x):
        self.x = x


cached = _functools._lru_cache_wrapper(lambda p: p.x * 2, 16, True, tuple)
pts = [Point(i) for i in range(10)]
res = [cached(p) for p in pts]
cached.cache_clear()
gc.collect()
print("lru typed heap:", res[:4], Point(5).x)

# 5. SimpleNamespace subclass GC traverse (was double-visiting __dict__)
#    and reflected ordering comparison.
class SubNS(types.SimpleNamespace):
    def __gt__(self, other):
        return "custom_gt"


s = SubNS(a=1)
ext_d = s.__dict__
s.loop = s
del s
gc.collect()
print("subns dict survived:", ext_d["a"])
print("ns reflected cmp:", types.SimpleNamespace() < SubNS())

# 6. sys.orig_argv does not alias sys.argv.
print("orig_argv distinct:", sys.orig_argv is not sys.argv)

# 7. posix.stat_result and time.struct_time dict reassignment safety.
old_sr = posix.stat_result
posix.stat_result = tuple
st = posix.stat(".")
print("stat still structseq:", type(st) is old_sr)
posix.stat_result = old_sr

old_st = time.struct_time
time.struct_time = tuple
tm = time.gmtime(0)
print("gmtime still structseq:", type(tm) is old_st, tm.tm_year)
time.struct_time = old_st

# 9. time.strftime embedded NUL (rejected in 3.12.0-3.12.3, accepted in 3.12.4+).
if sys.version_info < (3, 12, 4):
    try:
        time.strftime("a\x00b", time.gmtime(0))
        assert False
    except ValueError as e:
        assert "embedded null" in str(e)
else:
    assert time.strftime("a\x00b", time.gmtime(0)) == "a\x00b"
print("strftime nul ok")

# 10. FileIO fd overflow (> 2**31-1) and BytesIO seek overflow.
try:
    _io.FileIO(2**32 + 1)
except TypeError as e:
    print("fileio fd overflow:", e)
bio = io.BytesIO(b"hello")
bio.seek(3)
try:
    bio.seek(sys.maxsize, 1)
except OverflowError:
    print("bytesio seek overflow: OverflowError")

# 11. TextIOWrapper newline="\r\n" across chunk boundary & tell() on mid-file BOM.
raw = io.BytesIO(b"ab\r\ncd\r\n")
tw = io.TextIOWrapper(raw, encoding="utf-8", newline="\r\n")
tw._CHUNK_SIZE = 3
print("crlf boundary:", repr(tw.readline()), repr(tw.readline()))

raw2 = io.BytesIO("abcd".encode("utf-8-sig") + "\ufeffxy".encode("utf-8"))
tw2 = io.TextIOWrapper(raw2, encoding="utf-8-sig")
tw2._CHUNK_SIZE = 7
c1 = tw2.read(4)
p1 = tw2.tell()
c2 = tw2.read(1)
p2 = tw2.tell()
print("mid-file bom tell:", repr(c1), p1, repr(c2), p2)
