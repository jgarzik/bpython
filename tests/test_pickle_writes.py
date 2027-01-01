"""File-backed pickle writes around the frame size limit."""
import pickle


class Sink:
    def __init__(self):
        self.parts = []

    def write(self, data):
        self.parts.append(data)


for size in (65535, 65536, 70000):
    raw = b"a" * size
    for value in (raw, raw.decode(), bytearray(raw)):
        for protocol in (3, 4, 5):
            obj = [value, "tail"]
            stream = Sink()
            pickle.Pickler(stream, protocol).dump(obj)
            print(size, type(value).__name__, protocol,
                  [len(part) for part in stream.parts])
            assert b"".join(stream.parts) == pickle.dumps(obj, protocol)

for raw in (bytes(65536), bytearray(65536)):
    for value in (raw, pickle.PickleBuffer(raw)):
        stream = Sink()
        pickle.dump(value, stream, protocol=5)
        assert stream.parts[1] is value
        assert b"".join(stream.parts) == pickle.dumps(value, protocol=5)
        assert len(stream.parts) == 3
        pair = pickle.loads(pickle.dumps([value, value], protocol=5))
        assert pair[0] is pair[1]

# READONLY_BUFFER only wraps writable sources.
for value in (b"abc", memoryview(b"abc"), pickle.PickleBuffer(b"abc"),
              bytearray(b"abc"), memoryview(bytearray(b"abc"))):
    result = pickle.loads(b"\x80\x05\x97\x98.", buffers=[value])
    assert memoryview(result).readonly
    assert (result is value) == memoryview(value).readonly


class Shrink:
    def __reduce__(self):
        del items[offset + 1:]
        return int, (7,)


for proto in range(6):
    for offset in (0, 1, 999, 1000):
        items = [0] * offset + [Shrink(), 8, 9]
        restored = pickle.loads(pickle.dumps(items, proto))
        assert restored == [0] * offset + [7]
