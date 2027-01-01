"""Look up native docs both through the descriptor and after binding."""
import builtins
import doctest


class Packet(bytes):
    pass


for value in (bin, hex, oct, zip, int.bit_count, float.fromhex, bytes.hex,
              bytearray.hex, b"".hex, Packet().hex, bytearray().hex,
              memoryview(b"").hex, set.__or__, ValueError):
    print(value.__doc__)

for case in doctest.DocTestFinder().find(builtins):
    if case.examples:
        print(case.name, len(case.examples))
