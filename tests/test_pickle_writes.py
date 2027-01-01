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
