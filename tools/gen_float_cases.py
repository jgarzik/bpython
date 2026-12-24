#!/usr/bin/env python3.12
"""Generate src/pyo/floatcases_tests.blood: checksums of CPython's float
formatting and parsing over pseudo-random cases.

The cases come from a fixed generator that src/pyo/floattext_tests.blood
repeats step for step, so no case is stored: each block of cases is
reduced to one FNV-1a checksum of CPython's answers, and the Blood test
must arrive at the same checksum. A block that differs is printed case by
case with --dump N (formatting) or --dump-parse N, for comparison with
the lines the Blood side prints.

Formatting calls CPython's own PyOS_double_to_string through ctypes, so
every flag combination is CPython's. Parsing uses float().

    python3.12 tools/gen_float_cases.py            # rewrite the file
    python3.12 tools/gen_float_cases.py --check    # fail when it is stale
"""

import ctypes
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "src" / "pyo" / "floatcases_tests.blood"

MASK = (1 << 64) - 1
FRAC = (1 << 52) - 1
SIGN = 1 << 63

TEXT_BLOCKS = 64
TEXT_BLOCK_CASES = 500
PARSE_BLOCKS = 32
PARSE_BLOCK_CASES = 250
TEXT_SEED = 0x243F6A8885A308D3
PARSE_SEED = 0x13198A2E03707344
BLOCK_STEP = 0x1000003


class Rng:
    """splitmix64."""

    def __init__(self, seed):
        self.state = seed

    def next(self):
        self.state = (self.state + 0x9E3779B97F4A7C15) & MASK
        z = self.state
        z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & MASK
        z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & MASK
        return z ^ (z >> 31)


def fnv(h, data):
    for b in data:
        h = ((h ^ b) * 0x100000001B3) & MASK
    return h


FNV_START = 0xCBF29CE484222325


def from_bits(bits):
    return struct.unpack("<d", struct.pack("<Q", bits))[0]


def to_bits(x):
    return struct.unpack("<Q", struct.pack("<d", x))[0]


def case_float(kind, v):
    """The float of one formatting case."""
    sign = v & SIGN
    if kind == 0:
        return from_bits(v)
    if kind == 1:
        e = 1023 - 64 + ((v >> 52) & 0x7FF) % 128
        return from_bits((v & FRAC) | (e << 52) | sign)
    if kind == 2:
        return from_bits((v & FRAC) | sign)
    if kind == 3:
        e = (v >> 8) % 2046 + 1
        return from_bits(((e << 52) + (v & 7) - 3) | sign)
    if kind == 4:
        return float((v >> 8) % 10 ** ((v & 0xFF) % 17 + 1))
    n = (v >> 16) % (1 << 20) + 1
    j = (v & 0xFF) % 23
    if kind == 5:
        return n / float(1 << j)
    if kind == 6:
        return float(n) * float(10 ** j)
    return float(n) / float(10 ** j)


def case_spec(s):
    """The code, precision and flags of one formatting case."""
    code = "eEfFgGr"[s % 7]
    p = (s >> 8) & 0xFF
    if p < 200:
        precision = p % 20
    elif p < 250:
        precision = 20 + (s >> 16) % 60
    else:
        precision = (s >> 16) % 1100
    if code == "r":
        precision = 0
    return code, precision, (s >> 40) & 15


_to_string = ctypes.pythonapi.PyOS_double_to_string
_to_string.restype = ctypes.c_void_p
_to_string.argtypes = [ctypes.c_double, ctypes.c_char, ctypes.c_int,
                       ctypes.c_int, ctypes.c_void_p]
_free = ctypes.pythonapi.PyMem_Free
_free.argtypes = [ctypes.c_void_p]


def to_text(x, code, precision, flags):
    p = _to_string(x, code.encode(), precision, flags, None)
    try:
        return ctypes.string_at(p)
    finally:
        _free(p)


def text_block(rng, dump=False):
    h = FNV_START
    for _ in range(TEXT_BLOCK_CASES):
        kind = rng.next() & 7
        x = case_float(kind, rng.next())
        code, precision, flags = case_spec(rng.next())
        text = to_text(x, code, precision, flags)
        if dump:
            print(f"{to_bits(x):016x} {code} {precision} {flags} "
                  f"{text.decode()}")
        h = fnv(h, text + b"\n")
    return h


def digits_of(rng, n):
    out = []
    while len(out) < n:
        r = rng.next()
        for _ in range(16):
            out.append(chr(48 + r % 10))
            r //= 10
    return "".join(out[:n])


def midpoint(v):
    """The integer N and power of ten q with N * 10**q exactly halfway
    between the float with bits `v` (made finite) and the next one up."""
    biased = (v >> 52) & 0x7FF
    if biased == 0x7FF:
        biased = 0x7FE
    m = (v & FRAC) | (0 if biased == 0 else 1 << 52)
    e = (1 if biased == 0 else biased) - 1075
    n, q = 2 * m + 1, e - 1
    if q >= 0:
        return n << q, 0
    return n * 5 ** -q, q


def parse_text(rng):
    """The text of one parsing case."""
    r = rng.next()
    kind = r % 6
    sign = "-" if (r >> 63) else ""
    if kind in (0, 1, 4, 5):
        if kind == 0:
            nd = 1 + (r >> 8) % 25
        elif kind == 1:
            nd = 1 + (r >> 8) % 800
        elif kind == 4:
            nd = 17
        else:
            nd = 19 + (r >> 8) % 2
        d = digits_of(rng, nd)
        point = (r >> 20) % (nd + 1)
        text = d[:point] + "." + d[point:]
        if kind == 5:
            e = (r >> 32) % 50 - 25
        else:
            e = (r >> 32) % 700 - 350
        if (r >> 48) & 1 or kind >= 4:
            text += "e" + str(e)
        return sign + text
    v = rng.next()
    if kind == 3:
        # Subnormals and the top binade, where rounding changes shape.
        top = 0x7FE if (r >> 8) & 1 else 0
        v = (v & FRAC) | (top << 52)
    n, q = midpoint(v)
    variant = (r >> 16) % 4
    if variant == 1:
        n, q = n * 10 + 1, q - 1
    elif variant == 2:
        n, q = n * 10 - 1, q - 1
    d = str(n)
    if variant == 3:
        keep = min(len(d), 17 + (r >> 24) % 10)
        q += len(d) - keep
        d = d[:keep]
    return sign + d + "e" + str(q)


def parse_block(rng, dump=False):
    h = FNV_START
    for _ in range(PARSE_BLOCK_CASES):
        text = parse_text(rng)
        bits = to_bits(float(text))
        if dump:
            print(f"{bits:016x} {text}")
        h = fnv(h, struct.pack("<Q", bits))
    return h


def table(name, sums):
    lines = [f"pub const {name}: [u64; {len(sums)}] = ["]
    for i in range(0, len(sums), 3):
        row = ", ".join(f"0x{s:016X}" for s in sums[i:i + 3])
        lines.append(f"    {row},")
    lines.append("]")
    return "\n".join(lines)


def block_rng(seed, block):
    """Each block has its own stream, so blocks can be checked apart."""
    return Rng((seed + block * BLOCK_STEP) & MASK)


def generate():
    text_sums = [text_block(block_rng(TEXT_SEED, b))
                 for b in range(TEXT_BLOCKS)]
    parse_sums = [parse_block(block_rng(PARSE_SEED, b))
                  for b in range(PARSE_BLOCKS)]
    return "\n".join([
        "// Generated by tools/gen_float_cases.py. Do not edit.",
        "namespace bpython",
        "",
        f"pub const TFT_TEXT_CASES: u64 = {TEXT_BLOCK_CASES}",
        f"pub const TFT_PARSE_CASES: u64 = {PARSE_BLOCK_CASES}",
        f"pub const TFT_TEXT_SEED: u64 = 0x{TEXT_SEED:016X}",
        f"pub const TFT_PARSE_SEED: u64 = 0x{PARSE_SEED:016X}",
        f"pub const TFT_BLOCK_STEP: u64 = 0x{BLOCK_STEP:X}",
        "",
        "/// FNV-1a of CPython's text for each block of formatting cases.",
        table("TFT_TEXT_SUMS", text_sums),
        "",
        "/// FNV-1a of the bits CPython reads from each block of texts.",
        table("TFT_PARSE_SUMS", parse_sums),
        "",
    ])


def dump(block, parse):
    if parse:
        parse_block(block_rng(PARSE_SEED, block), dump=True)
    else:
        text_block(block_rng(TEXT_SEED, block), dump=True)


def main():
    if sys.version_info[:2] != (3, 12):
        sys.exit("gen_float_cases: run with python3.12")
    args = sys.argv[1:]
    if args[:1] in (["--dump"], ["--dump-parse"]):
        dump(int(args[1]), args[0] == "--dump-parse")
        return 0
    text = generate()
    if args == ["--check"]:
        if not OUT.exists() or OUT.read_text() != text:
            sys.exit(f"gen_float_cases: {OUT} is stale")
        return 0
    OUT.write_text(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
