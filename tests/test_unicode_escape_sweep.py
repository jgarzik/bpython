"""Compare UTF-8 and escaped output for every Unicode plane."""

import hashlib

for start in range(0, 0x110000, 0x10000):
    text = "".join(map(chr, range(start, start + 0x10000)))
    raw = text.encode("utf8", "surrogatepass")
    if raw.decode("utf8", "surrogatepass") != text:
        raise AssertionError(start)
    for data in (
        raw,
        text.encode("unicode_escape"),
        text.encode("raw_unicode_escape"),
        ascii(text).encode("ascii"),
        repr(text).encode("utf8"),
    ):
        print(start, len(data), hashlib.sha256(data).hexdigest())
