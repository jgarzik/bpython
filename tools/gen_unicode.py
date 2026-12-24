#!/usr/bin/env python3.12
"""Generate src/gen/unicode_data.blood: the Unicode character tables.

The data comes from the running python3.12 itself, so it is exactly what
CPython 3.12 (Unicode 15.0.0) answers: each property is read through the
`str` method or `unicodedata` function that exposes it, one code point at
a time.

Layout, as in CPython's Objects/unicodetype_db.h:

    UNI_INDEX1[c >> SHIFT]                    -> block number
    UNI_INDEX2[block << SHIFT | c & MASK]     -> record number
    UNI_REC_*[record]                         -> flags, case mappings, digits

A record's case fields are deltas to add to the code point. When the
record has UNI_EXTENDED_CASE, some mapping has several code points or the
case-folded form differs from the lowercase one, and each field is
`count << 24 | offset` into UNI_EXT.

Every property also gets a checksum over all code points, which a Blood
test recomputes through the lookup functions.

Run from the repository root: python3.12 tools/gen_unicode.py [--check]
"""

import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "src" / "gen" / "unicode_data.blood"
UNIDATA_VERSION = "15.0.0"
NCHARS = 0x110000

FLAGS = [
    ("ALPHA", 0x01), ("DECIMAL", 0x02), ("DIGIT", 0x04), ("LOWER", 0x08),
    ("LINEBREAK", 0x10), ("SPACE", 0x20), ("TITLE", 0x40), ("UPPER", 0x80),
    ("XID_START", 0x100), ("XID_CONTINUE", 0x200), ("PRINTABLE", 0x400),
    ("NUMERIC", 0x800), ("CASE_IGNORABLE", 0x1000), ("CASED", 0x2000),
    ("EXTENDED_CASE", 0x4000),
]
F = dict(FLAGS)
CASES = ["UPPER", "LOWER", "TITLE", "FOLD"]


def die(msg):
    sys.exit(f"gen_unicode.py: {msg}")


def is_cased(ch):
    """`_PyUnicode_IsCased`: title() lowercases what follows a cased one."""
    return (ch + "A").title()[-1] == "a"


def is_case_ignorable(ch, cased):
    """`_PyUnicode_IsCaseIgnorable`, read off the final-sigma rule.

    A sigma is final when a cased character precedes it, with only
    case-ignorable ones between, and no such sequence follows it.
    """
    if cased:
        return ("1" + ch + "\u03a3").lower()[-1] != "\u03c2"
    return ("A" + ch + "\u03a3").lower()[-1] == "\u03c2"


def char_flags(c):
    ch = chr(c)
    flags = 0
    decimal = unicodedata.decimal(ch, None)
    digit = unicodedata.digit(ch, None)
    title = unicodedata.category(ch) == "Lt"
    cased = is_cased(ch)
    if ch.isalpha():
        flags |= F["ALPHA"]
    if decimal is not None:
        flags |= F["DECIMAL"]
    if digit is not None:
        flags |= F["DIGIT"]
    if ch.isnumeric():
        flags |= F["NUMERIC"]
    if ch.isspace():
        flags |= F["SPACE"]
    if ch.islower():
        flags |= F["LOWER"]
    if ch.isupper():
        flags |= F["UPPER"]
    if title:
        flags |= F["TITLE"]
    if ch.isprintable():
        flags |= F["PRINTABLE"]
    if c != 0x5F and ch.isidentifier():
        flags |= F["XID_START"]
    if ("a" + ch).isidentifier():
        flags |= F["XID_CONTINUE"]
    if len(("a" + ch + "b").splitlines()) == 2:
        flags |= F["LINEBREAK"]
    if cased:
        flags |= F["CASED"]
    if is_case_ignorable(ch, cased):
        flags |= F["CASE_IGNORABLE"]

    # Cross-checks between the independent ways of reading a property.
    if ch.isdecimal() != (decimal is not None):
        die(f"U+{c:04X}: isdecimal disagrees with unicodedata.decimal")
    if ch.isdigit() != (digit is not None):
        die(f"U+{c:04X}: isdigit disagrees with unicodedata.digit")
    if ch.istitle() != (title or ch.isupper()):
        die(f"U+{c:04X}: istitle disagrees with category Lt")
    if cased != (ch.islower() or ch.isupper() or title):
        die(f"U+{c:04X}: Cased is not Lowercase | Uppercase | Lt")
    return flags, decimal or 0, digit or 0


def char_cases(c):
    """Full upper, lower, title and case-folded mappings, as lists."""
    ch = chr(c)
    return [[ord(x) for x in s]
            for s in (ch.upper(), ch.lower(), ch.title(), ch.casefold())]


class Tables:
    def __init__(self):
        self.records = [(0, 0, 0, 0, 0, 0, 0)]
        self.record_ids = {self.records[0]: 0}
        self.ext = []
        self.ext_at = {}
        self.index = [0] * NCHARS
        self.flags = [0] * NCHARS
        self.decimal = [0] * NCHARS
        self.digit = [0] * NCHARS
        self.cases = [None] * NCHARS

    def ext_ref(self, seq):
        key = tuple(seq)
        if key not in self.ext_at:
            self.ext_at[key] = len(self.ext)
            self.ext.extend(seq)
        return len(seq) << 24 | self.ext_at[key]

    def add(self, c):
        flags, decimal, digit = char_flags(c)
        cases = char_cases(c)
        upper, lower, title, fold = cases
        if all(len(m) == 1 for m in cases) and fold == lower:
            fields = tuple(m[0] - c for m in cases)
        else:
            flags |= F["EXTENDED_CASE"]
            fields = tuple(self.ext_ref(m) for m in cases)
        record = (flags, *fields, decimal, digit)
        if record not in self.record_ids:
            self.record_ids[record] = len(self.records)
            self.records.append(record)
        self.index[c] = self.record_ids[record]
        self.flags[c] = flags
        self.decimal[c] = decimal
        self.digit[c] = digit
        self.cases[c] = cases

    def split(self):
        """The shift that makes the two index levels smallest."""
        best = None
        for shift in range(4, 12):
            size = 1 << shift
            blocks = {}
            index1 = []
            index2 = []
            for start in range(0, NCHARS, size):
                block = tuple(self.index[start:start + size])
                if block not in blocks:
                    blocks[block] = len(blocks)
                    index2.extend(block)
                index1.append(blocks[block])
            width1 = 1 if len(blocks) <= 256 else 2
            cost = len(index1) * width1 + len(index2) * 2
            if best is None or cost < best[0]:
                best = (cost, shift, index1, index2)
        return best[1:]

    def lookup(self, c, shift, index1, index2):
        """The record a table reader finds for `c`."""
        block = index1[c >> shift]
        return self.records[index2[block << shift | c & ((1 << shift) - 1)]]

    def decode_case(self, c, record, which):
        field = record[1 + which]
        if not record[0] & F["EXTENDED_CASE"]:
            return [c + field]
        at = field & 0xFFFFFF
        return self.ext[at:at + (field >> 24)]

    def self_check(self, shift, index1, index2):
        for c in range(NCHARS):
            record = self.lookup(c, shift, index1, index2)
            want = (self.flags[c], self.decimal[c], self.digit[c])
            if (record[0], record[5], record[6]) != want:
                die(f"U+{c:04X}: table lookup gives the wrong record")
            for which in range(4):
                if self.decode_case(c, record, which) != self.cases[c][which]:
                    die(f"U+{c:04X}: table lookup gives the wrong mapping")


class Checksum:
    """FNV-1a over 64-bit values; the Blood test computes the same."""

    def __init__(self):
        self.h = 0xCBF29CE484222325

    def feed(self, v):
        self.h = ((self.h ^ v) * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF


def checksums(tab):
    out = []
    for name, bit in FLAGS:
        if name == "EXTENDED_CASE":
            continue
        s = Checksum()
        for c in range(NCHARS):
            if tab.flags[c] & bit:
                s.feed(c)
        out.append((name, s.h))
    for name, values, bit in (("DECIMAL_VALUE", tab.decimal, F["DECIMAL"]),
                              ("DIGIT_VALUE", tab.digit, F["DIGIT"])):
        s = Checksum()
        for c in range(NCHARS):
            if tab.flags[c] & bit:
                s.feed(c * 16 + values[c])
        out.append((name, s.h))
    for which, name in enumerate(CASES):
        s = Checksum()
        for c in range(NCHARS):
            mapped = tab.cases[c][which]
            if mapped != [c]:
                s.feed(c)
                s.feed(len(mapped))
                for m in mapped:
                    s.feed(m)
        out.append(("TO" + name, s.h))
    return out


def array(name, ty, values):
    out = [f"pub const {name}: [{ty}; {len(values)}] = ["]
    line = "   "
    for v in values:
        item = f" {v},"
        if len(line) + len(item) > 79:
            out.append(line)
            line = "   "
        line += item
    if line.strip():
        out.append(line)
    out.append("]\n")
    return out


def render(tab, shift, index1, index2):
    out = ["// Generated by tools/gen_unicode.py. Do not edit.",
           "namespace bpython\n",
           f"pub const UNI_SHIFT: u32 = {shift}",
           f"pub const UNI_MAX_EXPANSION: u64 = "
           f"{max(len(m) for cs in tab.cases for m in cs)}\n"]
    out.append("pub fn uni_unidata_version() -> str "
               f"{{ \"{UNIDATA_VERSION}\" }}\n")
    for name, bit in FLAGS:
        out.append(f"pub const UNI_{name}: u16 = 0x{bit:04X}")
    out.append("")
    for name, h in checksums(tab):
        out.append(f"pub const UNI_SUM_{name}: u64 = 0x{h:016X}")
    out.append("")
    ty1 = "u8" if max(index1) < 256 else "u16"
    out += array("UNI_INDEX1", ty1, index1)
    out += array("UNI_INDEX2", "u16", index2)
    recs = tab.records
    out += array("UNI_REC_FLAGS", "u16", [r[0] for r in recs])
    for which, name in enumerate(CASES):
        out += array(f"UNI_REC_{name}", "i32", [r[1 + which] for r in recs])
    out += array("UNI_REC_DECIMAL", "u8", [r[5] for r in recs])
    out += array("UNI_REC_DIGIT", "u8", [r[6] for r in recs])
    out += array("UNI_EXT", "u32", tab.ext)
    return "\n".join(out)


def main():
    if unicodedata.unidata_version != UNIDATA_VERSION:
        die(f"needs Unicode {UNIDATA_VERSION} (python3.12), but this "
            f"Python has {unicodedata.unidata_version}")
    check = "--check" in sys.argv[1:]
    tab = Tables()
    for c in range(NCHARS):
        tab.add(c)
    shift, index1, index2 = tab.split()
    tab.self_check(shift, index1, index2)
    text = render(tab, shift, index1, index2)
    old = OUT.read_text() if OUT.exists() else None
    if old != text:
        if check:
            die(f"{OUT.relative_to(ROOT)} is stale; run tools/gen_unicode.py")
        OUT.write_text(text)
    print(f"gen_unicode.py: {len(tab.records)} records, shift {shift}, "
          f"{len(index1)} + {len(index2)} index entries, "
          f"{len(tab.ext)} extended code points, "
          f"{'unchanged' if old == text else 'rewritten'}")


if __name__ == "__main__":
    main()
