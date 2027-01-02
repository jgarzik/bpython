"""Buffered read boundaries and independent duplex streams."""

import io
import sys


class Blocked(io.RawIOBase):
    def readable(self):
        return True

    def readinto(self, target):
        return None


raw = io.BytesIO(b"abc")
reader = io.BufferedReader(raw)
for operation in (lambda: reader.truncate(1), lambda: reader.read(-2)):
    try:
        print(operation())
    except (ValueError, io.UnsupportedOperation) as error:
        print(type(error).__name__)
print(raw.getvalue(), reader.tell())

reader = io.BufferedReader(Blocked(), 4)
print(reader.read(1), reader.read(4), reader.read())

pair = io.BufferedRWPair(io.BytesIO(b"foo\nbar\n"), io.BytesIO())
text = io.TextIOWrapper(pair, encoding="ascii")
text.write(text.readline())
print(repr(text.readline()))

storage = io.BytesIO(b"abc")
text = io.TextIOWrapper(storage, encoding="ascii")
text.read(1)
text.write("d")
text.flush()
print(storage.getvalue())

for cls in (io.BufferedReader, io.BufferedWriter, io.BufferedRandom):
    for step in ("close", "detach", "raw"):
        stream = cls(io.BytesIO(), 4096)
        size = sys.getsizeof(stream)
        if step == "raw":
            stream.raw.close()
            stream.close()
        else:
            getattr(stream, step)()
        print(cls.__name__, step, size - sys.getsizeof(stream))

# Early 3.12 releases can crash restoring None (gh-127182).
if sys.implementation.name != "cpython" or sys.version_info >= (3, 12, 10):
    for value in (1, None, ""):
        target = io.StringIO()
        try:
            target.__setstate__((value, "", 0, {}))
        except TypeError as exc:
            assert str(exc) == "initial_value must be str or None, not int"
        else:
            assert value != 1 and target.getvalue() == ""
