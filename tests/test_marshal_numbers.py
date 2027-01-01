"""Marshal reuses numbers only for cached ints and wire references."""

import io
import marshal
import struct


def check(value, a, b):
    assert type(a) is type(value) and type(b) is type(value)
    assert a == b == value and hash(a) == hash(value)
    assert {value: 1}[a] == 1 and len({a, b, value}) == 1
    assert a + b == 2 * value and a - b == 0
    assert abs(a) == abs(value) and (-a) == -value
    assert repr(a) == repr(value)
    assert sorted([a, value, b]) == [value] * 3
    return a is b, a is value, +a is a, type(a)(a) is a


for value in (-6, -5, 0, 256, 257, 123321, -(1 << 40), 1 << 80,
              -0.0, 1.2345, -87.5):
    for version in range(5):
        data = marshal.dumps((value, value), version)
        a, b = marshal.loads(data)
        info = check(value, a, b)
        assert check(value, *marshal.load(io.BytesIO(data))) == info
        print(version, value, info)
        # Newer formats must retain the aliasing of decoded objects.
        a2, b2 = marshal.loads(marshal.dumps((a, b), 4))
        assert (a2 is b2) == (a is b)


# A reference in a newer stream aliases only the designated wire object.
for item in (b"i" + struct.pack("<i", 257), b"I" + struct.pack("<q", -1234),
             b"g" + struct.pack("<d", -0.0), b"f\x03" + b"1.5"):
    flagged = bytes([item[0] | 128]) + item[1:]
    first, other, alias = marshal.loads(
        b")\x03" + flagged + item + b"r" + bytes(4))
    print(first, first is other, first is alias)


nan = marshal.loads(marshal.dumps(float("nan")))
print(float(nan) is nan, nan != nan)
