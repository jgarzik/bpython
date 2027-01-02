"""Check close error chains and bounded nonblocking writes."""

import io
import sys


class Raw(io.BytesIO):
    blocked = True

    def write(self, data):
        if self.blocked:
            return None
        return super().write(data)

    def close(self):
        raise RuntimeError("close")


raw = Raw()
writer = io.BufferedWriter(raw, 4)
writer.write(b"ab")
try:
    writer.write(b"cdef")
except BlockingIOError as error:
    print(len(error.args), getattr(error, "characters_written", None))
raw.blocked = False
writer.flush()
print(raw.getvalue())
raw.blocked = True
writer.write(b"x")
try:
    writer.close()
except RuntimeError as error:
    print(type(error.__context__).__name__)

try:
    io.BufferedReader(io.BytesIO(), sys.maxsize)
except (MemoryError, OverflowError):
    print("too large")
