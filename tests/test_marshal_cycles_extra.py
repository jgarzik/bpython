"""Tuple references can point to an ancestor still being decoded."""

import io
import marshal


def roundtrip(root, version, stream):
    if not stream:
        return marshal.loads(marshal.dumps(root, version))
    f = io.BytesIO()
    marshal.dump(root, f, version)
    f.write(b"!")
    f.seek(0)
    result = marshal.load(f)
    assert f.read() == b"!"
    return result


for version in (2, 3, 4):
    for stream in (False, True):
        shared = ([],)
        a, b = roundtrip((shared, shared), version, stream)
        print("shared", version, stream, a is b)

        root = ([], {})
        nested = ((root,),)
        root[0].append(nested)
        if version >= 3:
            root[1]["root"] = nested
        try:
            result = roundtrip(root, version, stream)
        except ValueError as exc:
            print("cycle", version, stream, str(exc))
        else:
            print("cycle", version, stream, result[0][0][0][0] is result,
                  result[1]["root"] is result[0][0])


# The length of the tuple exceeds the old stream allocation budget.
# The references appear before the bulk of the tuple has arrived.
large = ([], {}) + (None,) * (1 << 20)
large[0].append((large,))
large[1]["root"] = large
try:
    result = roundtrip(large, 4, True)
except ValueError as exc:
    print("large", str(exc))
else:
    print("large", len(result), result[0][0][0] is result,
          result[1]["root"] is result, result[-1])


# The wire format can also describe a loop made solely of tuples.
for stream in (False, True):
    def decode(data):
        if stream:
            return marshal.load(io.BytesIO(data))
        return marshal.loads(data)

    nested = decode(b"\xa9\1)\1r\0\0\0\0")
    print("tuple loop", stream, nested[0][0] is nested)

    # A later entry for the same key wins over the back-reference.
    replaced = decode(b"\xa9\1{Nr\0\0\0\0NT0")
    print("replaced", stream, replaced)

    # A reference index must outlive the first dictionary entry that held
    # the value, even after that entry has been overwritten.
    replaced = decode(b")\3{N\xdb\0\0\0\0NT0[\1\0\0\0Tr\0\0\0\0")
    print("retained", stream, replaced[1] is replaced[2], replaced[2])
