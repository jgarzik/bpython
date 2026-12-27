# Regression tests for Milestone 13 external review findings #1-#14.
import codecs
import dis
import io
import math
import os
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from collections import OrderedDict

# 1. COMPARE_OP mask bits match CPython 3.12 + cache_tag is non-empty str
expected_cmp_args = {"<": 2, "<=": 26, "==": 40, "!=": 55, ">": 68, ">=": 92}
for op, want in expected_cmp_args.items():
    co = compile(f"a {op} b", "<t>", "eval")
    ins = [i for i in dis.get_instructions(co) if i.opname == "COMPARE_OP"][0]
    assert ins.arg == want, (op, ins.arg, want)
assert isinstance(sys.implementation.cache_tag, str)
assert sys.implementation.cache_tag.endswith("-312")
if sys.implementation.name != "cpython":
    assert not sys.implementation.cache_tag.startswith("cpython-")

# 2. BufferedWriter preserves unwritten data on exception during flush / write
class PartialRaw(io.RawIOBase):
    def __init__(self, fail_on):
        self.written = bytearray()
        self.calls = 0
        self.fail_on = fail_on

    def writable(self):
        return True

    def write(self, b):
        self.calls += 1
        if self.calls == self.fail_on:
            raise KeyboardInterrupt()
        n = min(3, len(b))
        self.written.extend(b[:n])
        return n

r = PartialRaw(fail_on=2)
bw = io.BufferedWriter(r, buffer_size=10)
bw.write(b"abcdefghi")
try:
    bw.flush()
    assert False, "expected KeyboardInterrupt"
except KeyboardInterrupt:
    pass
bw.flush()
assert bytes(r.written) == b"abcdefghi", bytes(r.written)

# 3. big5hkscs & JIS X 0213 StreamWriter.reset() flushes pending char
for enc, ch, want in [
    ("big5hkscs", "\u00ca", b"\x88f"),
    ("big5hkscs", "\u00ea", b"\x88\xa7"),
    ("euc_jisx0213", "\u00e6", b"\xa9\xdc"),
    ("shift_jisx0213", "\u00e6", b"\x85{"),
    ("iso2022_jp_2004", "\u00e6", b"\x1b$(Q)\\\x1b(B"),
]:
    buf = io.BytesIO()
    w = codecs.getwriter(enc)(buf)
    w.write(ch)
    w.reset()
    assert buf.getvalue() == want, (enc, buf.getvalue(), want)

# 4. OrderedDict repr() and copy() raise no KeyError under concurrent threads
od = OrderedDict((i, i) for i in range(50))
stop = False
od_errs = []

def od_writer():
    while not stop:
        for i in range(50):
            od.pop(i, None)
            od[i] = i

def od_reader(fn):
    try:
        for _ in range(1500):
            fn(od)
    except Exception as e:
        od_errs.append(e)

tw = threading.Thread(target=od_writer)
tr1 = threading.Thread(target=od_reader, args=(repr,))
tr2 = threading.Thread(target=od_reader, args=(lambda d: d.copy(),))
tw.start()
tr1.start()
tr2.start()
tr1.join()
tr2.join()
stop = True
tw.join()
assert not od_errs, od_errs[:5]

# 5. PYTHONPYCACHEPREFIX and -X pycache_prefix
with tempfile.TemporaryDirectory() as td:
    pfx = os.path.join(td, "pfx")
    base_env = {k: v for k, v in os.environ.items()
                if k not in ("PYTHONPYCACHEPREFIX", "PYTHONDONTWRITEBYTECODE")}
    env_p = dict(base_env, PYTHONPYCACHEPREFIX=pfx)
    out = subprocess.check_output(
        [sys.executable, "-c", "import sys; print(sys.pycache_prefix)"],
        env=env_p, text=True).strip()
    assert out == pfx, out
    out_e = subprocess.check_output(
        [sys.executable, "-E", "-c", "import sys; print(sys.pycache_prefix)"],
        env=env_p, text=True).strip()
    assert out_e == "None", out_e
    xpfx = os.path.join(td, "xpfx")
    out_x = subprocess.check_output(
        [sys.executable, "-X", f"pycache_prefix={xpfx}", "-c",
         "import sys; print(sys.pycache_prefix)"],
        env=env_p, text=True).strip()
    assert out_x == xpfx, out_x
    out_xe = subprocess.check_output(
        [sys.executable, "-X", "pycache_prefix=", "-c",
         "import sys; print(sys.pycache_prefix)"],
        env=env_p, text=True).strip()
    assert out_xe == "None", out_xe

    # Verify importing writes into pycache_prefix, leaving source dir clean
    srcdir = os.path.join(td, "src")
    os.mkdir(srcdir)
    with open(os.path.join(srcdir, "zmod_pfx.py"), "w") as f:
        f.write("X = 42\n")
    env_p2 = dict(env_p, PYTHONPATH=srcdir)
    subprocess.check_call(
        [sys.executable, "-c", "import zmod_pfx; assert zmod_pfx.X == 42"],
        env=env_p2)
    assert not os.path.exists(os.path.join(srcdir, "__pycache__"))
    assert os.path.isdir(pfx)

# 6. sys.executable skips non-executable file with same basename earlier on PATH
with tempfile.TemporaryDirectory() as td:
    decoy_dir = os.path.join(td, "decoy")
    os.mkdir(decoy_dir)
    base = os.path.basename(sys.executable)
    decoy = os.path.join(decoy_dir, base)
    with open(decoy, "w") as f:
        f.write("not executable\n")
    os.chmod(decoy, 0o644)
    real_dir = os.path.dirname(os.path.abspath(sys.executable))
    env_path = dict(os.environ, PATH=decoy_dir + os.pathsep + real_dir)
    got_exe = subprocess.check_output(
        [base, "-c", "import sys; print(sys.executable)"],
        env=env_path, text=True).strip()
    assert os.path.realpath(got_exe) != os.path.realpath(decoy), got_exe
    assert os.access(got_exe, os.X_OK), got_exe

# 7. SSL keylog_filename fd has FD_CLOEXEC (does not leak across exec)
with tempfile.TemporaryDirectory() as td:
    kl = os.path.join(td, "kl.txt")
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.keylog_filename = kl
    child_fds = subprocess.check_output(
        [sys.executable, "-c",
         "import os\n"
         "targets = []\n"
         "for fd in os.listdir('/proc/self/fd'):\n"
         "    try: targets.append(os.readlink('/proc/self/fd/' + fd))\n"
         "    except OSError: pass\n"
         "print('\\n'.join(targets))\n"],
        close_fds=False, text=True)
    assert kl not in child_fds, child_fds

# 8 & 9. ISO-2022 ESC & rejection + F_ESCTHROUGH literal mode
for enc in ("iso2022_jp", "iso2022_jp_2", "iso2022_jp_ext", "iso2022_kr"):
    try:
        b"\x1b&@A".decode(enc)
        assert False, f"expected UnicodeDecodeError for {enc}"
    except UnicodeDecodeError:
        pass
assert b"\x1b&@\x1b$B!\"".decode("iso2022_jp") == "、"
assert b"\x1b[31m\xe9".decode("iso2022_jp") == "\x1b[31mé"
assert b"\x1b[31m\x1b$B!\"\n\x1b$B!\"\x1b(B".decode("iso2022_jp") == "\x1b[31m\x1b$B!\"\n、"
assert b"\x1b[31m\x1b$B!\"\x1b(B".decode("iso2022_jp") == "\x1b[31m\x1b$B!\""

# 10. time.strftime field widths pad text/space directives with spaces
st = time.struct_time((2026, 12, 27, 9, 5, 3, 6, 361, 0))
assert time.strftime("%10B", st) == "  December", repr(time.strftime("%10B", st))
assert time.strftime("%5a", st) == "  Sun", repr(time.strftime("%5a", st))
assert time.strftime("%10e", st) == "        27", repr(time.strftime("%10e", st))
assert time.strftime("%12D", st) == "    12/27/26", repr(time.strftime("%12D", st))
assert time.strftime("%5d", st) == "00027", repr(time.strftime("%5d", st))

# 11. SSL exception subclasses are mutable while base SSLError is immutable
try:
    setattr(ssl.SSLError, "_bp_test_attr", 1)
    assert False, "expected TypeError on SSLError"
except TypeError:
    pass
for cls in (ssl.SSLZeroReturnError, ssl.SSLWantReadError,
            ssl.SSLWantWriteError, ssl.SSLSyscallError, ssl.SSLEOFError):
    setattr(cls, "_bp_test_attr", 1)
    assert getattr(cls, "_bp_test_attr") == 1
    delattr(cls, "_bp_test_attr")

# 12. SSLContext.get_ciphers() uses OpenSSL long names (OBJ_nid2ln)
ctx_c = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
ciphers = {c["name"]: c for c in ctx_c.get_ciphers()}
if "TLS_AES_256_GCM_SHA384" in ciphers:
    c = ciphers["TLS_AES_256_GCM_SHA384"]
    assert c["symmetric"] == "aes-256-gcm", c
    assert c["kea"] == "kx-any", c
    assert c["auth"] == "auth-any", c

# 13. math.nextafter zero sign with and without steps=
assert math.copysign(1.0, math.nextafter(-5e-324, 0.0)) == -1.0
assert math.copysign(1.0, math.nextafter(-5e-324, 0.0, steps=1)) == 1.0
assert math.copysign(1.0, math.nextafter(5e-324, -0.0)) == 1.0
assert math.copysign(1.0, math.nextafter(5e-324, -0.0, steps=1)) == -1.0

# 14. CJK decoders do not swallow valid ASCII after an unmapped lead byte
assert b'\xa4{"x'.decode("gbk", "ignore") == '{"x'
assert b"\xc8Z<b>".decode("cp949", "ignore") == "Z<b>"
assert b"\xa1\xa0x".decode("gb2312", "ignore") == "x"
assert b"\xa1\x7fx".decode("big5", "ignore") == "\x7fx"

print("external_review_m13_ok")
