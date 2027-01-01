"""Blob seek errors leave the cursor alone. Closed handles reject exit."""

import os
import sqlite3


def probe(fn, *args):
    try:
        print(fn(*args))
    except Exception as exc:
        print(type(exc).__name__, str(exc))


db = sqlite3.connect(":memory:")
try:
    db.execute("create table b(data blob)")
    db.execute("insert into b values (zeroblob(8))")
    b = db.blobopen("b", "data", 1)
    b.seek(1)
    for origin in (os.SEEK_SET, os.SEEK_CUR, os.SEEK_END):
        for offset in ((1 << 31) - 1, 1 << 31, -(1 << 31)):
            probe(b.seek, offset, origin)
            print(b.tell())
    probe(b.seek, -1, os.SEEK_END)
    print(b.tell())
    for key in (1.5, "a", slice(2, 3.5)):
        probe(lambda: b[key])
        probe(lambda: b.__setitem__(key, b"x"))
    probe(b.read, 1 << 31)
    for key in (1.5, 0, slice(1, 3)):
        probe(b.__delitem__, key)
    probe(b.__setitem__, slice(0, 0), b"x")
    probe(b.__exit__)
    probe(b.__exit__, None, None, None)
    probe(b.__exit__, None, None, None)
    probe(b.close)
finally:
    db.close()
