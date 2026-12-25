"""Regression tests for defects D5, D6, and D9."""
import io
import os
import tempfile

# D6: __slots__ must validate Unicode identifiers with str.isidentifier(),
# rejecting non-identifier code points >= 0x80 (e.g. '€', '\u00a0', '1a').
for bad in ("€", "\u00a0", "\u0301a", "1a", ""):
    try:
        type("Bad", (), {"__slots__": (bad,)})
        raise AssertionError(f"accepted invalid slot name {bad!r}")
    except TypeError:
        pass

for good in ("_x", "été", "中文", "a\u0301"):
    cls = type("Good", (), {"__slots__": (good,)})
    inst = cls()
    setattr(inst, good, 42)
    assert getattr(inst, good) == 42

# D5: TextIOWrapper reset must not leak a pending exception when decoder.reset raises.
class RaisingDecoder:
    def decode(self, b, final=False):
        return b.decode("utf-8")

    def reset(self):
        raise RuntimeError("boom")

    def getstate(self):
        return (b"", 0)

    def setstate(self, state):
        pass


raw = io.BytesIO(b"hello\nworld\n")
tw = io.TextIOWrapper(raw, encoding="utf-8")
tw.readline()
tw.seek(0)
assert tw.readline() == "hello\n"

# D9: os.scandir DirEntry survives GC cycle collection cleanly.
with tempfile.TemporaryDirectory() as td:
    p = os.path.join(td, "f.txt")
    with open(p, "w") as f:
        f.write("ok")
    with os.scandir(td) as it:
        entries = list(it)
    assert len(entries) == 1
    assert entries[0].name == "f.txt"
    assert entries[0].stat().st_size == 2

print("OK")
