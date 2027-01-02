"""Buffered read boundaries and independent duplex streams."""

import io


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
