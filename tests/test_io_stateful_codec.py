"""Exercise incremental codec state across chunk boundaries and seeks."""

import codecs
import io


class Decoder(codecs.IncrementalDecoder):
    def __init__(self, errors):
        super().__init__(errors)
        self.reset()

    def reset(self):
        self.shift = 0

    def decode(self, data, final=False):
        out = []
        for byte in data:
            if byte == 33:
                self.shift ^= 32
            else:
                out.append(chr(byte ^ self.shift))
        return "".join(out)

    def getstate(self):
        return b"", self.shift

    def setstate(self, state):
        _, self.shift = state


def lookup(name):
    if name == "shift_case":
        return codecs.CodecInfo(
            name=name,
            encode=None,
            decode=None,
            incrementaldecoder=Decoder,
        )


codecs.register(lookup)
stream = io.TextIOWrapper(
    io.BufferedReader(io.BytesIO(b"ab!cdef!gh")), "shift_case"
)
stream._CHUNK_SIZE = 3
print(stream.read(4))
cookie = stream.tell()
print(stream.read())
stream.seek(cookie)
print(stream.read())
