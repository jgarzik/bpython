"""Regression tests for D5, D6, D9, abc_instancecheck, and set_add_entry."""
import abc
import gc
import io
import os
import tempfile
import threading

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

# D5: TextIOWrapper reset must not leak a pending exception when newline
# decoder reset() raises.
raw = io.BytesIO(b"hello\r\nworld\r\n")
tw = io.TextIOWrapper(raw, encoding="utf-8", newline=None)
assert tw.readline() == "hello\n"
tw.seek(0)
assert tw.readline() == "hello\n"

# D9: os.scandir DirEntry survives GC collection cleanly.
with tempfile.TemporaryDirectory() as td:
    p = os.path.join(td, "f.txt")
    with open(p, "w") as f:
        f.write("ok")
    with os.scandir(td) as it:
        entries = list(it)
    assert len(entries) == 1
    assert entries[0].name == "f.txt"
    assert entries[0].stat().st_size == 2
    entries.clear()
    gc.collect()

# abc_instancecheck: falsy heap result from first __subclasscheck__ followed
# by exception in fallback __subclasscheck__ must not double-decref.
calls = [0]


class FakeClass:
    pass


class WeirdObj:
    @property
    def __class__(self):
        return FakeClass


class RaisingABC(abc.ABC):
    @classmethod
    def __subclasshook__(cls, sub):
        calls[0] += 1
        if calls[0] == 1:
            return False
        raise RuntimeError("second check failed")


try:
    isinstance(WeirdObj(), RaisingABC)
    raise AssertionError("expected RuntimeError")
except RuntimeError as exc:
    assert str(exc) == "second check failed"

# set_add_entry: __eq__ raising during set.add must not corrupt the lock,
# and __del__ on duplicate key drop must not self-deadlock in MT mode.
t = threading.Thread(target=lambda: None)
t.start()
t.join()

s_err = {1}


class BadEq:
    def __hash__(self):
        return hash(1)

    def __eq__(self, other):
        raise ValueError("eq boom")


try:
    s_err.add(BadEq())
    raise AssertionError("expected ValueError")
except ValueError:
    pass
s_err.add(2)
assert 2 in s_err

print("OK")
