"""Exercise every byte in both positions of a hexadecimal pair."""
import binascii

for i in range(256):
    for pair in (bytes((i, 48)), bytes((48, i))):
        try:
            decoded = binascii.unhexlify(pair)
        except binascii.Error:
            decoded = None
        print(i, decoded, binascii.a2b_qp(b"=" + pair))

for text in ("A0", "0b", "Ff", "1g", "g2", "0é", "Ā0"):
    for parse in (bytes.fromhex, bytearray.fromhex, float.fromhex):
        try:
            print(parse(text))
        except ValueError as exc:
            print(str(exc))
