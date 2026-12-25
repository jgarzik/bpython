#!/usr/bin/env python3.12
"""Generate src/gen/unicodedata_tables.blood for the native unicodedata module.

Extracts Unicode 15.0.0 and frozen 3.2.0 property tables, decompositions,
canonical composition pairs, front-coded character names, name lookup hash
index, aliases, and named sequences directly from CPython 3.12's unicodedata
(supplemented by Perl's Unicode 15.0.0 unicore files for aliases/sequences,
each verified against CPython's unicodedata.lookup()).

Run from the repository root: python3.12 tools/gen_unicodedata.py [--check]
"""

import glob
import re
import sys
import unicodedata as ud
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "src" / "gen" / "unicodedata_tables.blood"
NCHARS = 0x110000

B64 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz-_"
assert len(B64) == 64

ALGO_PREFIXES = [
    ("CJK UNIFIED IDEOGRAPH-", [
        (0x3400, 0x4DBF), (0x4E00, 0x9FFF), (0x20000, 0x2A6DF),
        (0x2A700, 0x2B739), (0x2B740, 0x2B81D), (0x2B820, 0x2CEA1),
        (0x2CEB0, 0x2EBE0), (0x30000, 0x3134A), (0x31350, 0x323AF),
    ]),
    ("CJK COMPATIBILITY IDEOGRAPH-", [
        (0xF900, 0xFA6D), (0xFA70, 0xFAD9), (0x2F800, 0x2FA1D),
    ]),
    ("KHITAN SMALL SCRIPT CHARACTER-", [(0x18B00, 0x18CD5)]),
    ("NUSHU CHARACTER-", [(0x1B170, 0x1B2FB)]),
]


def is_algo_cp(c):
    if 0xAC00 <= c <= 0xD7A3:
        return True
    for _, ranges in ALGO_PREFIXES:
        for lo, hi in ranges:
            if lo <= c <= hi:
                return True
    return False


def fnv1a_36(s):
    """36-bit FNV-1a hash of uppercase ASCII bytes."""
    h = 0xCBF29CE484222325
    for b in s.encode("ascii"):
        h = ((h ^ b) * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return (h ^ (h >> 28)) & ((1 << 36) - 1)


def enc_b64(val, width):
    out = []
    for _ in range(width):
        out.append(B64[val & 63])
        val >>= 6
    out.reverse()
    return "".join(out)


def split_two_level(index):
    best = None
    for shift in range(5, 11):
        size = 1 << shift
        blocks = {}
        idx1 = []
        idx2 = []
        for start in range(0, NCHARS, size):
            blk = tuple(index[start:start + size])
            bid = blocks.get(blk)
            if bid is None:
                bid = len(blocks)
                blocks[blk] = bid
                idx2.extend(blk)
            idx1.append(bid)
        cost = len(idx1) + len(idx2)
        if best is None or cost < best[0]:
            best = (cost, shift, idx1, idx2)
    return best[1:]


def load_aliases_and_seqs():
    unicore_dirs = sorted(glob.glob("/usr/share/perl/*/unicore"))
    if not unicore_dirs:
        sys.exit("gen_unicodedata.py: /usr/share/perl/*/unicore not found")
    unicore = None
    for d in reversed(unicore_dirs):
        vp = Path(d) / "version"
        if vp.exists() and vp.read_text(encoding="utf-8").strip() == ud.unidata_version:
            unicore = d
            break
    if unicore is None:
        sys.exit(
            f"gen_unicodedata.py: no Perl unicore matching Unicode {ud.unidata_version}"
        )

    seqs = {}
    with open(f"{unicore}/NamedSequences.txt", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            name, cps = [x.strip() for x in line.split(";")]
            want = "".join(chr(int(h, 16)) for h in cps.split())
            try:
                got = ud.lookup(name)
            except KeyError:
                continue
            assert got == want, (name, got, want)
            seqs[name] = [int(h, 16) for h in cps.split()]

    aliases = {}
    name_pl = Path(f"{unicore}/Name.pl").read_text(encoding="utf-8")
    for m in re.finditer(r"([A-Z][A-Z0-9 -]{1,90})", name_pl):
        s = m.group(1).strip()
        if s in aliases or s in seqs:
            continue
        try:
            got = ud.lookup(s)
        except KeyError:
            continue
        if len(got) == 1 and ud.name(got, None) != s:
            aliases[s] = ord(got)
    return aliases, seqs


def emit_u16_array(name, vals):
    out = [f"pub const {name}: [u16; {len(vals)}] = ["]
    line = "   "
    for v in vals:
        item = f" {v},"
        if len(line) + len(item) > 79:
            out.append(line)
            line = "   "
        line += item
    out.append(line)
    out.append("]")
    return "\n".join(out)


def emit_u32_array(name, vals):
    out = [f"pub const {name}: [u32; {len(vals)}] = ["]
    line = "   "
    for v in vals:
        item = f" {v},"
        if len(line) + len(item) > 79:
            out.append(line)
            line = "   "
        line += item
    out.append(line)
    out.append("]")
    return "\n".join(out)


def emit_u64_array(name, vals):
    out = [f"pub const {name}: [u64; {len(vals)}] = ["]
    line = "   "
    for v in vals:
        item = f" 0x{v:X}u64,"
        if len(line) + len(item) > 79:
            out.append(line)
            line = "   "
        line += item
    out.append(line)
    out.append("]")
    return "\n".join(out)


def emit_str_array(name, vals):
    items = ", ".join(f'"{v}"' for v in vals)
    return f"pub const {name}: [str; {len(vals)}] = [{items}]"


def emit_f64_array(name, vals):
    out = [f"pub const {name}: [f64; {len(vals)}] = ["]
    line = "   "
    for v in vals:
        s = repr(v)
        if "." not in s and "e" not in s and "E" not in s:
            s += ".0"
        item = f" {s},"
        if len(line) + len(item) > 79:
            out.append(line)
            line = "   "
        line += item
    out.append(line)
    out.append("]")
    return "\n".join(out)


def emit_long_str(name, text):
    # Escape backslashes, quotes, `$` (Blood interpolation), and newlines
    escaped = (
        text.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("$", "$$")
        .replace("\n", "\\n")
    )
    return f'pub const {name}: str = "{escaped}"'


def generate():
    u32 = ud.ucd_3_2_0

    cats = []
    cat_id = {}
    bidis = []
    bidi_id = {}
    eaws = []
    eaw_id = {}
    nums = []
    num_id = {}

    recs = []
    rec_id = {}
    idx15 = [0] * NCHARS
    idx32 = [0] * NCHARS

    def intern_prop(db, c):
        ch = chr(c)
        cat = db.category(ch)
        if cat not in cat_id:
            cat_id[cat] = len(cats)
            cats.append(cat)
        bidi = db.bidirectional(ch)
        if bidi not in bidi_id:
            bidi_id[bidi] = len(bidis)
            bidis.append(bidi)
        eaw = db.east_asian_width(ch)
        if eaw not in eaw_id:
            eaw_id[eaw] = len(eaws)
            eaws.append(eaw)
        comb = db.combining(ch)
        mir = db.mirrored(ch)
        dec = db.decimal(ch, -1)
        dig = db.digit(ch, -1)
        nv = db.numeric(ch, None)
        if nv is None:
            ni = 0
        else:
            if nv not in num_id:
                num_id[nv] = len(nums) + 1
                nums.append(nv)
            ni = num_id[nv]
        packed = (
            cat_id[cat]
            | (bidi_id[bidi] << 5)
            | (comb << 10)
            | (eaw_id[eaw] << 18)
            | (mir << 21)
            | ((dec + 1) << 22)
            | ((dig + 1) << 26)
            | (ni << 30)
        )
        rid = rec_id.get(packed)
        if rid is None:
            rid = len(recs)
            rec_id[packed] = rid
            recs.append(packed)
        return rid

    for c in range(NCHARS):
        idx15[c] = intern_prop(ud, c)
        idx32[c] = intern_prop(u32, c)

    p15_shift, p15_i1, p15_i2 = split_two_level(idx15)
    p32_shift, p32_i1, p32_i2 = split_two_level(idx32)

    # Decompositions
    dtags = [""]
    dtag_id = {"": 0}
    decomp_cps = []
    decomp_keys = []
    decomp_meta = []
    for c in range(NCHARS):
        d = ud.decomposition(chr(c))
        if not d:
            continue
        parts = d.split()
        if parts[0].startswith("<"):
            tag = parts[0]
            if tag not in dtag_id:
                dtag_id[tag] = len(dtags)
                dtags.append(tag)
            tid = dtag_id[tag]
            cps = [int(x, 16) for x in parts[1:]]
        else:
            tid = 0
            cps = [int(x, 16) for x in parts]
        off = len(decomp_cps)
        decomp_cps.extend(cps)
        decomp_keys.append(c)
        decomp_meta.append((tid << 24) | (len(cps) << 16) | off)

    # Canonical composition pairs
    comp_pairs = []
    for c in range(NCHARS):
        if 0xAC00 <= c <= 0xD7A3:
            continue
        d = ud.decomposition(chr(c))
        if d and not d.startswith("<"):
            parts = [int(x, 16) for x in d.split()]
            if len(parts) == 2 and ud.normalize("NFC", chr(parts[0]) + chr(parts[1])) == chr(c):
                comp_pairs.append(((parts[0] << 21) | parts[1], c))
    comp_pairs.sort()
    comp_keys = [k for k, _ in comp_pairs]
    comp_vals = [v for _, v in comp_pairs]

    # Non-algorithmic names (front-coded by codepoint with checkpoints every 64)
    names = []
    for c in range(NCHARS):
        if is_algo_cp(c):
            continue
        n = ud.name(chr(c), None)
        if n is not None:
            names.append((c, n))

    CKPT_STEP = 64
    ckpt_cps = []
    ckpt_offs = []
    blob_parts = []
    blob_len = 0
    prev_name = ""
    prev_cp = 0

    for i, (cp, name) in enumerate(names):
        if i % CKPT_STEP == 0:
            ckpt_cps.append(cp)
            ckpt_offs.append(blob_len)
            plen = 0
            prev_cp = cp
            delta_str = "."
        else:
            plen = 0
            lim = min(len(prev_name), len(name), 77)
            while plen < lim and prev_name[plen] == name[plen]:
                plen += 1
            dcp = cp - prev_cp
            delta_str = "." if dcp == 1 else f":{dcp:x}:"
            prev_cp = cp

        if plen < 26:
            pstr = chr(ord("a") + plen)
        elif plen < 52:
            pstr = "{" + chr(ord("a") + plen - 26)
        else:
            pstr = "}" + chr(ord("a") + plen - 52)

        entry = f"{pstr}{delta_str}{name[plen:]}\n"
        blob_parts.append(entry)
        blob_len += len(entry)
        prev_name = name

    names_blob = "".join(blob_parts)

    # Hash index for O(log N) lookup(name): 10-byte fixed records sorted by 36-bit hash
    hash_entries = []
    for cp, name in names:
        h = fnv1a_36(name)
        hash_entries.append((h, cp))
    hash_entries.sort()
    hash_blob = "".join(enc_b64(h, 6) + enc_b64(cp, 4) for h, cp in hash_entries)

    # Aliases and named sequences (sorted by name for binary search or linear scan)
    aliases, seqs = load_aliases_and_seqs()
    alias_lines = []
    for k in sorted(aliases):
        alias_lines.append(f"{k}={aliases[k]:x}\n")
    aliases_blob = "".join(alias_lines)

    seq_lines = []
    for k in sorted(seqs):
        cps_hex = " ".join(f"{c:x}" for c in seqs[k])
        seq_lines.append(f"{k}={cps_hex}\n")
    seqs_blob = "".join(seq_lines)

    # Self-check sizes
    assert len(cats) <= 32
    assert len(bidis) <= 32
    assert len(eaws) <= 8
    assert len(nums) < 1024
    assert len(dtags) < 32
    assert len(decomp_cps) < 65536

    parts = [
        "// Generated by tools/gen_unicodedata.py from CPython 3.12 (Unicode 15.0.0).",
        "// Do not edit by hand.",
        "namespace bpython",
        "",
        f'pub const UCD_VERSION: str = "{ud.unidata_version}"',
        f'pub const UCD32_VERSION: str = "{u32.unidata_version}"',
        f"pub const UCD_P15_SHIFT: u32 = {p15_shift}",
        f"pub const UCD_P32_SHIFT: u32 = {p32_shift}",
        f"pub const UCD_NAME_HASH_COUNT: u64 = {len(hash_entries)}",
        f"pub const UCD_NAME_CKPT_STEP: u64 = {CKPT_STEP}",
        "",
        emit_str_array("UCD_CATS", cats),
        emit_str_array("UCD_BIDIS", bidis),
        emit_str_array("UCD_EAWS", eaws),
        emit_str_array("UCD_DTAGS", dtags),
        emit_f64_array("UCD_NUMS", nums),
        emit_u64_array("UCD_P_RECS", recs),
        emit_u16_array("UCD_P15_IDX1", p15_i1),
        emit_u16_array("UCD_P15_IDX2", p15_i2),
        emit_u16_array("UCD_P32_IDX1", p32_i1),
        emit_u16_array("UCD_P32_IDX2", p32_i2),
        emit_u32_array("UCD_DECOMP_KEYS", decomp_keys),
        emit_u32_array("UCD_DECOMP_META", decomp_meta),
        emit_u32_array("UCD_DECOMP_CPS", decomp_cps),
        emit_u64_array("UCD_COMP_KEYS", comp_keys),
        emit_u32_array("UCD_COMP_VALS", comp_vals),
        emit_u32_array("UCD_NAME_CP_CKPT", ckpt_cps),
        emit_u32_array("UCD_NAME_OFF_CKPT", ckpt_offs),
        emit_long_str("UCD_NAMES_BLOB", names_blob),
        emit_long_str("UCD_NAME_HASH_BLOB", hash_blob),
        emit_long_str("UCD_ALIASES_BLOB", aliases_blob),
        emit_long_str("UCD_SEQS_BLOB", seqs_blob),
        "",
    ]
    return "\n".join(parts)


def main():
    if sys.version_info[:2] != (3, 12) or ud.unidata_version != "15.0.0":
        sys.exit(
            f"gen_unicodedata.py requires Python 3.12 (Unicode 15.0.0); "
            f"got {sys.version_info[:2]} / {ud.unidata_version}"
        )
    check = "--check" in sys.argv
    text = generate()
    if check:
        if not OUT.exists() or OUT.read_text(encoding="utf-8") != text:
            sys.exit(f"gen_unicodedata.py: {OUT} is out of date")
        print("gen_unicodedata.py: up to date")
    else:
        OUT.write_text(text, encoding="utf-8")
        print(f"gen_unicodedata.py: wrote {OUT} ({len(text)} bytes)")


if __name__ == "__main__":
    main()
