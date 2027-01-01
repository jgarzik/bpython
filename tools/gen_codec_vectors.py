#!/usr/bin/env python3.12
"""Generate test vectors for the built-in codecs, with CPython as oracle.

    python3.12 tools/gen_codec_vectors.py
        rewrite src/gen/codecs_vectors_tests.blood

    python3.12 tools/gen_codec_vectors.py --check
        fail if src/gen/codecs_vectors_tests.blood is stale

    python3.12 tools/gen_codec_vectors.py --bin FILE [--scale N]
        write a larger table to FILE; run it with
        BPYTHON_CODEC_VECTORS=FILE blood test -k BPYTHON_CODEC_VECTORS

Each vector is one conversion: `str(data, encoding, errors)`,
`text.encode(encoding, errors)`, `codecs.charmap_decode(data, errors,
mapping)` or `codecs.charmap_encode(text, errors, mapping)`, and what
python3.12 gave for it: the result, or the exception with every field
of a UnicodeDecodeError or UnicodeEncodeError. The inputs are edge
cases built by hand (every truncation point of a multi-byte sequence,
overlong forms, surrogates, byte order marks) and seeded random text,
valid and damaged; the charmap mappings are random str tables and
dicts, with values of every accepted and refused kind.

A vector is packed as

    u8  op              0 decode, 1 encode, 2 charmap_decode,
                        3 charmap_encode
    u8  n, n bytes      encoding name (n = 255: no argument)
    u8  n, n bytes      errors name (n = 255: no argument)
    u16 n, n bytes      input: the bytes, or the text
    op 2, 3:            the mapping: u8 kind, then
                        0 None: nothing
                        1 str: u16 n, n bytes of text
                        2 dict: u16 count, then for each item a u32 key
                          and a u8 kind of value: 0 None; 1 int, an i32;
                          2 str and 3 bytes, u16 n and n bytes; 4 an
                          empty tuple; 5 True
    u8  outcome         0 result, 1 UnicodeDecodeError,
                        2 UnicodeEncodeError, 3 another exception
    outcome 0:          u16 n, n bytes: the text, or the bytes
    outcome 1, 2, 3:    u8 noted: 1 when the exception carries the note
                        "decoding with 'NAME' codec failed" (or
                        "encoding")
    outcome 1:          u8 skip: the exception's object is the input
                        without its first `skip` bytes
    outcome 1, 2:       u8 n, n bytes: encoding; u16 start; u16 end;
                        u8 n, n bytes: reason
    outcome 3:          u8 n, n bytes: "TypeName: message"

with integers little-endian and text as UTF-8 in which a lone surrogate
is three bytes ("surrogatepass"). The table ends with op 255.
"""

import argparse
import codecs
import random
import re
import struct
import sys
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "src" / "gen" / "codecs_vectors_tests.blood"

HANDLERS = [None, "strict", "ignore", "replace", "backslashreplace",
            "surrogateescape", "surrogatepass", "xmlcharrefreplace",
            "namereplace", "nosuchhandler"]

# Spellings of each codec's name; the first is used most.
NAMES = {
    "utf-8": ["utf-8", "utf8", "UTF-8", "U8", "utf_8", "cp65001", None],
    "utf-8-sig": ["utf-8-sig", "UTF_8_SIG"],
    "ascii": ["ascii", "us-ascii", "646", "ANSI_X3.4-1968"],
    "latin-1": ["latin-1", "iso-8859-1", "L1", "latin1", "cp819"],
    "charmap": ["charmap"],
    "utf-16": ["utf-16", "UTF16", "u16"],
    "utf-16-le": ["utf-16-le", "UTF-16LE", "utf_16_le"],
    "utf-16-be": ["utf-16-be", "UTF-16BE", "UnicodeBigUnmarked"],
    "utf-32": ["utf-32", "UTF32", "u32"],
    "utf-32-le": ["utf-32-le", "UTF-32LE"],
    "utf-32-be": ["utf-32-be", "utf_32_be"],
    "utf-7": ["utf-7", "UTF7", "u7"],
    "unicode-escape": ["unicode-escape", "unicode_escape"],
    "raw-unicode-escape": ["raw-unicode-escape", "RAW_UNICODE_ESCAPE"],
}

# A well-formed \N{name} escape needs the character names, which bpython
# does not have.
NAMED_ESCAPE = re.compile(rb"\\N\{[^}]+\}")


def text_bytes(s):
    return s.encode("utf-8", "surrogatepass")


def short(b):
    return struct.pack("<B", len(b)) + b


def name_field(s):
    return b"\xff" if s is None else short(s.encode("ascii"))


def long(b):
    return struct.pack("<H", len(b)) + b


def pack_mapping(mapping):
    if mapping is None:
        return b"\x00"
    if isinstance(mapping, str):
        return b"\x01" + long(text_bytes(mapping))
    out = [b"\x02" + struct.pack("<H", len(mapping))]
    for key, value in mapping.items():
        out.append(struct.pack("<I", key))
        if value is None:
            out.append(b"\x00")
        elif value is True:
            out.append(b"\x05")
        elif isinstance(value, int):
            out.append(b"\x01" + struct.pack("<i", value))
        elif isinstance(value, str):
            out.append(b"\x02" + long(text_bytes(value)))
        elif isinstance(value, bytes):
            out.append(b"\x03" + long(value))
        else:
            assert value == ()
            out.append(b"\x04")
    return b"".join(out)


def outcome(op, name, errors, data, mapping=None):
    """The packed outcome of one conversion under CPython."""
    kw = {}
    if name is not None:
        kw["encoding"] = name
    if errors is not None:
        kw["errors"] = errors
    try:
        if op == 0:
            got = text_bytes(str(data, **kw) if kw else data.decode())
        elif op == 1:
            got = data.encode(**kw)
        elif op == 2:
            got = text_bytes(codecs.charmap_decode(data, errors, mapping)[0])
        else:
            got = codecs.charmap_encode(data, errors, mapping)[0]
    except Exception as e:
        return failure(op, name, data, e)
    return b"\x00" + struct.pack("<H", len(got)) + got


def failure(op, name, data, e):
    """The packed exception. A codec reached through the registry, not
    by one of CPython's shortcut names, leaves a note on what it
    raises."""
    notes = getattr(e, "__notes__", [])
    verb = "encoding" if op == 1 else "decoding"
    assert notes in ([], [f"{verb} with '{name}' codec failed"])
    noted = struct.pack("<B", len(notes))
    if not isinstance(e, (UnicodeDecodeError, UnicodeEncodeError)):
        return b"\x03" + noted + short(f"{type(e).__name__}: {e}".encode())
    span = (short(e.encoding.encode()) + struct.pack("<HH", e.start, e.end)
            + short(e.reason.encode()))
    assert e.args[1] is e.object
    if isinstance(e, UnicodeEncodeError):
        assert e.object is data
        return b"\x02" + noted + span
    # utf-8-sig decodes what follows the signature.
    skip = len(data) - len(e.object)
    assert e.object == data[skip:]
    return b"\x01" + noted + struct.pack("<B", skip) + span


def pack(op, name, errors, data, mapping=None):
    raw = data if op in (0, 2) else text_bytes(data)
    table = pack_mapping(mapping) if op >= 2 else b""
    return (struct.pack("<B", op) + name_field(name) + name_field(errors)
            + long(raw) + table + outcome(op, name, errors, data, mapping))


# ---- inputs to decode ---------------------------------------------------

CONT = [0x00, 0x41, 0x7F, 0x80, 0x8F, 0x90, 0x9F, 0xA0, 0xBF, 0xC0, 0xFF]
SAMPLE = "aé\x80ÿĀ߿ࠀ€\ud7ff\ue000\ufeff\uffff\U00010000😀\U0010ffff"


def random_text(rng, n, planes="alsbx"):
    """Text whose characters are drawn from the classes `planes` names:
    ASCII, Latin-1, the BMP, astral ("x"), UTF-7 punctuation ("p") and
    lone surrogates ("s")."""
    out = []
    for _ in range(n):
        p = rng.choice(planes)
        if p == "a":
            out.append(chr(rng.randrange(0x80)))
        elif p == "l":
            out.append(chr(rng.randrange(0x80, 0x100)))
        elif p == "b":
            c = rng.randrange(0x100, 0x10000)
            out.append(chr(c if not 0xD800 <= c < 0xE000 else 0x20AC))
        elif p == "x":
            out.append(chr(rng.randrange(0x10000, 0x110000)))
        elif p == "p":
            out.append(rng.choice("+-/~\\ A"))
        else:
            out.append(chr(rng.choice([
                0xD800, 0xDBFF, 0xDC00, 0xDC80, 0xDCFF, 0xDFFF,
                rng.randrange(0xD800, 0xE000),
                rng.randrange(0xDC80, 0xDD00)])))
    return "".join(out)


def damage(rng, data):
    """One random edit of a byte string."""
    b = bytearray(data)
    how = rng.randrange(5)
    at = rng.randrange(len(b) + 1)
    if how == 0 and b:
        del b[at % len(b):]
    elif how == 1 and b:
        b[at % len(b)] = rng.choice([0x00, 0x41, 0x80, 0xBF, 0xC0, 0xED,
                                     0xF4, 0xFF, rng.randrange(256)])
    elif how == 2:
        b.insert(at, rng.randrange(256))
    elif how == 3 and b:
        del b[at % len(b)]
    else:
        b[at:at] = rng.choice([b"\xff", b"\xed\xa0\x80", b"\xc0\x80",
                               b"\xf4\x90\x80\x80", b"+", b"\\", b"\x00"])
    return bytes(b)


LEADS = [0x80, 0xBF, 0xC0, 0xC1, 0xC2, 0xC3, 0xDF, 0xE0, 0xE1, 0xEC, 0xED,
         0xEE, 0xEF, 0xF0, 0xF1, 0xF3, 0xF4, 0xF5, 0xF7, 0xF8, 0xFB, 0xFC,
         0xFD, 0xFE, 0xFF]


def utf8_edges(full):
    """Hand-built UTF-8: every lead byte with each kind of second byte,
    and three- and four-byte sequences around every boundary. `full`
    takes every lead byte and third byte, not a selection."""
    out = [bytes([b]) for b in range(256)]
    for lead in (range(0x80, 0x100) if full else LEADS):
        for c in CONT:
            out.append(bytes([lead, c]))
    for lead in (0xE0, 0xE1, 0xEC, 0xED, 0xEE, 0xEF):
        for c1 in (0x7F, 0x80, 0x9F, 0xA0, 0xBF, 0xC0):
            for c2 in (0x41, 0x7F, 0x80, 0xBF, 0xC0):
                out.append(bytes([lead, c1, c2]))
                out.append(b"a" + bytes([lead, c1, c2]) + b"b")
    for lead in (0xF0, 0xF1, 0xF3, 0xF4, 0xF5, 0xF8, 0xFC):
        for c1 in (0x7F, 0x80, 0x8F, 0x90, 0xBF, 0xC0):
            out.append(bytes([lead, c1]) + b"z")
            for c2 in (0x41, 0x80, 0xBF, 0xC0):
                out.append(bytes([lead, c1, c2]))
                if not full and c2 in (0x41, 0xC0):
                    continue
                for c3 in (0x41, 0x80, 0xBF, 0xC0):
                    out.append(bytes([lead, c1, c2, c3]))
    whole = SAMPLE.encode("utf-8", "surrogatepass")
    out += [whole[:i] for i in range(len(whole) + 1)]
    out += [whole[i:] for i in range(len(whole))]
    out += [b"\xef\xbb\xbf", b"\xef\xbb\xbfabc", b"\xef\xbb",
            b"\xef\xbb\xbf\xff",
            b"\xef\xbb\xbf\xef\xbb\xbfx", b"\xed\xa0\x80\xed\xb0\x80",
            b"\xed\xb2\x80", b"\xed\xa0", b"x\xed\xbf\xbfy", b"\xc0\xaf",
            b"\xe0\x80\xaf", b"\xf0\x80\x80\xaf", b"\xf8\x88\x80\x80\x80",
            b"abcdefgh\xc3", b"abcdefg\xe2\x82", b"abcdefghijklmnop\xff" * 3,
            b"\x80" * 9, b"ab\xffcd\xfe\xfdef", b""]
    return out


def utf8_random(rng, n):
    out = []
    for _ in range(n):
        base = random_text(rng, rng.randrange(1, 9), "albx")
        data = base.encode()
        for _ in range(rng.randrange(1, 4)):
            data = damage(rng, data)
        out.append(data)
        out.append(bytes(rng.choice([0x41, 0x80, 0xBF, 0xC2, 0xE0, 0xED,
                                     0xF0, 0xF4, rng.randrange(256)])
                         for _ in range(rng.randrange(1, 10))))
    out.append(random_text(rng, 300, "aaaalbx").encode())
    out.append(b"plain ascii text, long enough for whole words " * 5)
    return out


def units16(rng, n):
    return [rng.choice([0x41, 0xE9, 0x20AC, 0xD800, 0xDBFF, 0xDC00, 0xDFFF,
                        0xFEFF, 0xFFFE, 0xFFFF, rng.randrange(0x10000)])
            for _ in range(n)]


def utf16_inputs(rng, n):
    out = [b"", b"\xff", b"\xff\xfe", b"\xfe\xff", b"\xff\xfe\xff\xfe",
           b"\xfe\xff\xfe\xff", b"\xff\xfeA", b"\xfe\xff\x00", b"A\x00\xd8",
           b"\x00\xd8", b"\x00\xd8A\x00", b"\x00\xdc", b"\x00\xdcA\x00",
           b"\x00\xd8\x00\xdc", b"\xd8\x00\xdc\x00", b"\x00\xd8\x00\xdcx",
           b"\x00\xd8\x00", b"\xd8\x00\xdc", b"\x00\xd8\x00\xd8\x00\xdc",
           b"A\x00B\x00C\x00D\x00E\x00F\x00G\x00H\x00I\x00\xff"]
    for order in ("<", ">"):
        whole = SAMPLE.encode("utf-16-le" if order == "<" else "utf-16-be",
                              "surrogatepass")
        out += [whole[:i] for i in range(len(whole) + 1)]
        for _ in range(n):
            units = units16(rng, rng.randrange(1, 7))
            data = struct.pack(order + "%dH" % len(units), *units)
            data = rng.choice([b"", b"", b"\xff\xfe", b"\xfe\xff"]) + data
            out.append(data + bytes(rng.randrange(256)
                                    for _ in range(rng.choice([0, 0, 1]))))
    return out


def utf32_inputs(rng, n):
    out = [b"", b"\xff", b"\xff\xfe", b"\xff\xfe\x00", b"\xff\xfe\x00\x00",
           b"\x00\x00\xfe\xff", b"\xff\xfe\x00\x00A", b"\x00\x00\xfe\xffA\x00",
           b"\xff\xfe\x00\x00\xff\xfe\x00\x00", b"\x00\xd8\x00\x00",
           b"\x00\x00\xd8\x00", b"\x00\x00\x11\x00", b"\x00\x11\x00\x00",
           b"\xff\xff\xff\xff", b"\xff\xff\x10\x00", b"\x00\x10\xff\xff",
           b"A\x00\x00\x00B\x00\x00", b"\x00\x00\x00A\x00\x00\x00"]
    for order in ("<", ">"):
        whole = SAMPLE.encode("utf-32-le" if order == "<" else "utf-32-be",
                              "surrogatepass")
        out += [whole[:i] for i in range(len(whole) + 1)]
        for _ in range(n):
            units = [rng.choice([0x41, 0xE9, 0x20AC, 0xD800, 0xDFFF, 0xFEFF,
                                 0xFFFE0000, 0x10FFFF, 0x110000, 0xFFFFFFFF,
                                 0x1F600, rng.randrange(0x110000),
                                 rng.randrange(1 << 32)])
                     for _ in range(rng.randrange(1, 5))]
            data = struct.pack(order + "%dI" % len(units), *units)
            data = rng.choice([b"", b"", b"\xff\xfe\x00\x00",
                               b"\x00\x00\xfe\xff"]) + data
            extra = rng.choice([0, 0, 1, 2, 3])
            out.append(data + bytes(rng.randrange(256) for _ in range(extra)))
    return out


def utf7_inputs(rng, n):
    out = [b"", b"+", b"+-", b"a+-b", b"+AGk-", b"+AGk", b"+AGkA", b"+AGkAb",
           b"+AGkAbg", b"+AGkAbgB", b"+AGkAbgB0-", b"+2D3eAA-", b"+2D3eAA",
           b"+2D0-", b"+2D0", b"+2D0A", b"+2D3-", b"+3gA-", b"+2D0AQQ-",
           b"+2D3YPQ-", b"+!", b"+\xff", b"a\x80b", b"\xff", b"+AGk!x",
           b"+AGkx", b"+AA", b"+AAA", b"+AAB-", b"+AAAA-", b"+/v8-", b"++",
           b"++-", b"+-+-", b"+AGk-+AGk-", b"+AGk\n", b"~\\", b"+A", b"+A-",
           b"+AB-", b"+2D3eAA.", b"+2D0x", b"a+2D0", b"+AGkAb\xff",
           b"+AG\xffk"]
    alphabet = b"+-/AZaz09 ~\\\x80\xff=,!2D3eG"
    for _ in range(n):
        data = random_text(rng, rng.randrange(1, 7), "aalbxp").encode("utf-7")
        out.append(data)
        out.append(damage(rng, data))
        out.append(bytes(rng.choice(alphabet)
                         for _ in range(rng.randrange(1, 10))))
        out.append(b"+" + bytes(rng.choice(b"AQgw/+019azDd")
                                for _ in range(rng.randrange(1, 12)))
                   + rng.choice([b"", b"-", b"x", b"\xff", b"-a"]))
    return out


ESC_TOKENS = [b"\\", b"\\\\", b"x", b"u", b"U", b"N", b"{", b"}", b"0", b"1",
              b"7", b"8", b"9", b"a", b"f", b"F", b"g", b"\n", b"'", b'"',
              b"\x80", b"\xe9", b"\xff", b"\\x41", b"\\u20ac", b"\\U0001f600",
              b"\\U00110000", b"\\Uffffffff", b"\\ud800", b"\\N{}", b"\\N{",
              b"\\N", b"\\777", b"\\400", b"\\8", b"\\q", b"\\t", b"\\\n",
              b"\\x4", b"\\u12", b"\\U0001f6", b"\\xg0", b"\\u12g4", b"A"]


def escape_inputs(rng, n):
    out = [b"", b"\\", b"a\\", b"\\\\", b"\\x", b"\\u", b"\\U", b"\\N"]
    out += ESC_TOKENS
    out += [t + b"z" for t in ESC_TOKENS] + [b"z" + t for t in ESC_TOKENS]
    for _ in range(n):
        out.append(b"".join(rng.choice(ESC_TOKENS)
                            for _ in range(rng.randrange(1, 7))))
    return [d for d in out if not NAMED_ESCAPE.search(d)]


def byte_inputs(rng, n):
    out = [b"", b"\x00", b"\x7f", b"\x80", b"\xff", b"abc\x80", b"\x80abc",
           b"abcdefgh\xff", b"abcdefghijklmnopqrstuvwxyz",
           b"\x80\x81\x82\x83\x84",
           bytes(range(256)), b"12345678" * 9 + b"\xe9"]
    for _ in range(n):
        out.append(bytes(rng.choice([0x41, 0x7F, 0x80, 0xFF,
                                     rng.randrange(256)])
                         for _ in range(rng.randrange(1, 12))))
    return out


def decode_inputs(rng, scale, full):
    u8 = utf8_edges(full) + utf8_random(rng, 40 * scale)
    u16 = utf16_inputs(rng, 14 * scale)
    u32 = utf32_inputs(rng, 10 * scale)
    plain = byte_inputs(rng, 10 * scale)
    esc = escape_inputs(rng, 40 * scale)
    return {
        "utf-8": u8,
        "utf-8-sig": [d for d in u8 if d[:1] == b"\xef"]
                     + [b"\xef\xbb\xbf" + d for d in u8[::7]],
        "ascii": plain,
        "latin-1": plain[::2],
        "charmap": plain[::5],
        "utf-16": u16,
        "utf-16-le": u16[::2],
        "utf-16-be": u16[1::2],
        "utf-32": u32,
        "utf-32-le": u32[::2],
        "utf-32-be": u32[1::2],
        "utf-7": utf7_inputs(rng, 25 * scale),
        "unicode-escape": esc,
        "raw-unicode-escape": esc,
    }


# ---- inputs to encode ---------------------------------------------------

def encode_inputs(rng, scale):
    out = ["", "a", "abc", "é", "ÿ", "Ā", "€", "😀", "a€b😀c", SAMPLE,
           "\ud800", "\udc00", "\udc80", "\udcff", "\udfff", "\ud800\udc00",
           "\udc80\udcff", "\udc80\ud800", "\ud800\udc80", "a\udc80b",
           "\udc80\udc81\ud800\udc82", "é\udcff€", "\udc7f\udd00",
           "ab\ud83d", "\ude00cd", "\x00\x7f\x80\xff", "+-", "a+b", "~\\",
           "A+ImIDkQ.", "Hi Mom -☺-!", "日本語", "\t\n\r\x1f\x7f", "'\"\\",
           "é€" * 3, "€é\udc80" * 2, "😀\udc80😀", "\ud83d\ude00",
           "é" * 40, "abcdefgh" * 6 + "é", "€" * 33, "😀" * 17,
           "plain ascii text, long enough for whole words " * 3]
    for _ in range(30 * scale):
        out.append(random_text(rng, rng.randrange(1, 9)))
        out.append(random_text(rng, rng.randrange(1, 7), "al"))
        out.append(random_text(rng, rng.randrange(1, 6), "abss"))
    return out


# ---- charmap ------------------------------------------------------------

CHARMAP_BYTES = b"abcXYZ\x00\x80\xe9\xff01"
CHARMAP_TEXT = "ab\xe9\u20ac\U0001f600\udc80\udcff\ud800?&#;0123456789\\xucdf"
DECODE_VALUES = [0x41, 0xE9, 0x20AC, 0x1F600, 0xD800, 0x10FFFF, 0, 0x41, 0xE9,
                 "x", "\xe9\u20ac", "", "\U0001f600", "\udc80", "xyz",
                 "\ufffeab",
                 0xFFFE, "\ufffe", None, None, -1, 0x110000, 2 ** 31 - 1, (),
                 True]
ENCODE_VALUES = [0, 0x41, 0x80, 0xFF, 0x3F, 0x61, 0x7A, 0x31, b"", b"Z",
                 b"\xff\x00q", b"ab", None, None, None, 256, -1, 1000, (),
                 True]


def decode_table(rng):
    """A str used as a decoding table, of a usual or an unusual size."""
    size = rng.choice([0, 1, 98, 128, 256, 256, 256, 300])
    text = random_text(rng, size, "aalbx")
    return "".join("\ufffe" if rng.random() < 0.05 else c for c in text)


def random_dict(rng, keys, values, sure):
    """A mapping of most of `keys`; the values in `sure` are the common
    ones, which keeps whole conversions free of errors often enough."""
    out = {}
    for key in keys:
        if rng.random() < 0.8:
            pool = sure if rng.random() < 0.7 else values
            out[key] = rng.choice(pool)
    return out


def charmap_cases(rng, scale, full):
    cases = []
    turn = 0
    for _ in range(40 * scale):
        kind = rng.randrange(8)
        if kind == 0:
            mapping = None
        elif kind < 4:
            mapping = decode_table(rng)
        else:
            mapping = random_dict(rng, sorted(set(CHARMAP_BYTES)),
                                  DECODE_VALUES, DECODE_VALUES[:16])
        for _ in range(6):
            turn += 1
            data = bytes(rng.choice(CHARMAP_BYTES)
                         for _ in range(rng.randrange(9)))
            handlers = HANDLERS if full else [TURNS[turn % len(TURNS)]]
            for errors in handlers:
                cases.append(pack(2, None, errors, data, mapping))
    for _ in range(40 * scale):
        mapping = None
        if rng.randrange(8):
            mapping = random_dict(rng, sorted(set(map(ord, CHARMAP_TEXT))),
                                  ENCODE_VALUES, ENCODE_VALUES[:12])
        for _ in range(6):
            turn += 1
            text = "".join(rng.choice(CHARMAP_TEXT)
                           for _ in range(rng.randrange(9)))
            handlers = HANDLERS if full else [TURNS[turn % len(TURNS)]]
            for errors in handlers:
                if errors == "namereplace" and charmap_failing(text, mapping):
                    continue
                cases.append(pack(3, None, errors, text, mapping))
    return cases


def charmap_failing(text, mapping):
    """Whether `mapping` lacks a character. Other errors do not count."""
    try:
        codecs.charmap_encode(text, "strict", mapping)
    except UnicodeEncodeError:
        return True
    except Exception:
        return False
    return False


# ---- assembling a table -------------------------------------------------

# The order the handlers take turns in when each input meets only one.
TURNS = [None, "strict", "ignore", "replace", "strict", "backslashreplace",
         "surrogateescape", "strict", "surrogatepass", "xmlcharrefreplace",
         "namereplace", "nosuchhandler"]
NO_ERRORS = ("utf-7", "unicode-escape", "raw-unicode-escape")


def table(seed, scale, full):
    """The packed vectors. With `full` each input meets every error
    handler; otherwise the handlers take turns."""
    rng = random.Random(seed)
    cases = []
    turn = 0
    for codec, inputs in decode_inputs(rng, scale, full).items():
        spell = NAMES[codec]
        for data in inputs:
            turn += 1
            name = spell[turn % len(spell)] if turn % 4 == 0 else spell[0]
            handlers = HANDLERS if full else [TURNS[turn % len(TURNS)]]
            for errors in handlers:
                cases.append(pack(0, name, errors, data))
    texts = encode_inputs(rng, scale)
    for codec, spell in NAMES.items():
        for text in texts:
            turn += 1
            name = spell[turn % len(spell)] if turn % 4 == 0 else spell[0]
            handlers = HANDLERS if full else [TURNS[turn % len(TURNS)]]
            if codec in NO_ERRORS and not full and turn % 3 != 0:
                continue
            for errors in handlers:
                if errors == "namereplace" and failing(text, name):
                    continue
                cases.append(pack(1, name, errors, text))
    return cases + charmap_cases(rng, scale, full)


def failing(text, name):
    """True when encoding raises under `strict`, which is when an error
    handler runs. `namereplace` needs the character names."""
    try:
        text.encode(name or "utf-8")
    except UnicodeEncodeError:
        return True
    return False


HEADER = '''/// Test vectors for the built-in codecs: conversions and what
/// python3.12 gave for each, exceptions and their fields included.
///
/// Generated by tools/gen_codec_vectors.py, which documents the format;
/// do not edit. `tcodec_run` in codecs_tests.blood runs a table.
namespace bpython
'''


def blood_source(cases, per_table):
    parts = [HEADER]
    tables = [cases[i:i + per_table] for i in range(0, len(cases), per_table)]
    for k, chunk in enumerate(tables):
        text = (b"".join(chunk) + b"\xff").hex()
        lines = "\n".join("    " + text[i:i + 72]
                          for i in range(0, len(text), 72))
        parts.append(f'\npriv const CODEC_VECTORS_{k}: str = """\n{lines}\n'
                     f'    """\n')
    for k, chunk in enumerate(tables):
        parts.append(f'''
test "codec vectors, table {k}: {len(chunk)} conversions match CPython" {{
    provide {{ Sys }} {{
        let w = test_world()
        let t = test_thread(w)
        defer Thread.release(move t)
        let blob = tcodec_unhex(CODEC_VECTORS_{k})
        assert tcodec_run(w, mut t, blob, {len(chunk)}) == ""
    }}
}}
''')
    return "".join(parts)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--bin", help="write a binary table to this file")
    ap.add_argument("--scale", type=int, default=1,
                    help="multiplies the number of random inputs")
    ap.add_argument("--seed", type=int, default=312)
    ap.add_argument("--check", action="store_true",
                    help="verify generated file is up to date")
    args = ap.parse_args()
    if sys.version_info[:2] != (3, 12):
        sys.exit("gen_codec_vectors: run with python3.12, the oracle")
    warnings.simplefilter("ignore")

    if args.bin:
        cases = table(args.seed, args.scale, True)
        Path(args.bin).write_bytes(b"".join(cases) + b"\xff")
    else:
        cases = table(args.seed, args.scale, False)
        text = blood_source(cases, 2500)
        if args.check:
            if not OUT.exists() or OUT.read_text() != text:
                sys.exit(f"gen_codec_vectors: {OUT} is stale; "
                         "run python3.12 tools/gen_codec_vectors.py")
            print(f"gen_codec_vectors.py: up to date ({len(cases)} vectors)")
            return
        OUT.write_text(text)
    size = sum(len(c) for c in cases)
    print(f"{len(cases)} vectors, {size} bytes")


if __name__ == "__main__":
    main()
