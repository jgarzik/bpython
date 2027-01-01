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
