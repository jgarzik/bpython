# Encoding names: spellings, aliases, names of codecs that are not text
# encodings, and names that select nothing.

R = {'seed': 3120000}


def rnd(n):
    """The next pseudo-random number below `n`."""
    R['seed'] = R['seed'] * 16807 % 2147483647
    return R['seed'] % n


def pick(alphabet, most):
    """Up to `most` pseudo-random characters of `alphabet`."""
    s = ''
    n = rnd(most + 1)
    while len(s) < n:
        s = s + alphabet[rnd(len(alphabet))]
    return s


def outcome(e):
    if isinstance(e, UnicodeDecodeError) or isinstance(e, UnicodeEncodeError):
        return type(e).__name__
    return type(e).__name__ + ': ' + ascii(str(e))


def decode(data, encoding, errors):
    try:
        return ascii(str(data, encoding, errors))
    except Exception as e:
        return outcome(e)


def encode(text, encoding, errors):
    try:
        return ascii(str(text.encode(encoding, errors), 'latin-1'))
    except Exception as e:
        return outcome(e)


HANDLERS = {0: 'strict', 1: 'ignore', 2: 'replace', 3: 'backslashreplace',
            4: 'surrogateescape', 5: 'surrogatepass',
            6: 'xmlcharrefreplace', 7: 'nosuchhandler'}


def decode_all(encoding, raw):
    """Decodes the bytes whose values are the characters of `raw` with
    every handler."""
    data = raw.encode('latin-1')
    h = 0
    while h < len(HANDLERS):
        print(encoding, HANDLERS[h], ascii(raw),
              decode(data, encoding, HANDLERS[h]))
        h += 1


def encode_all(encoding, text):
    h = 0
    while h < len(HANDLERS):
        print(encoding, HANDLERS[h], ascii(text),
              encode(text, encoding, HANDLERS[h]))
        h += 1


def decode_sweep(encoding, alphabet, count, most):
    i = 0
    while i < count:
        decode_all(encoding, pick(alphabet, most))
        i += 1


def encode_sweep(encoding, alphabet, count, most):
    i = 0
    while i < count:
        encode_all(encoding, pick(alphabet, most))
        i += 1


def decode_prefixes(encoding, text):
    """Decodes every prefix of the encoded form of `text`."""
    whole = str(text.encode(encoding, 'surrogatepass'), 'latin-1')
    part = ''
    i = 0
    while i < len(whole):
        decode_all(encoding, part)
        part = part + whole[i]
        i += 1
    decode_all(encoding, part)


# Text from every plane, with lone surrogates of each kind.
TEXT = ('aZ\x00\x7f\x80\xe9\xff\u0100\u20ac\ud7ff\ud800\udbff\udc00\udc80'
        '\udcff\udfff\ue000\ufeff\uffff\U00010000\U0001f600\U0010ffff+-~\\')
SAMPLE = 'a\xe9\u20ac\ud7ff\ue000\ufeff\U00010000\U0001f600\U0010ffff\udc80z'

NAMES = {0: 'utf-8', 1: 'UTF-8', 2: 'utf8', 3: 'UTF8', 4: 'utf_8', 5: 'U8',
         6: 'utf', 7: 'UTF', 8: 'cp65001', 9: 'utf 8', 10: ' utf-8 ',
         11: 'utf--8', 12: 'utf.8', 13: 'utf8_ucs2', 14: 'utf8-ucs4',
         15: 'utf-8-sig', 16: 'utf_8_sig', 17: 'UTF-8-SIG', 18: 'utf8-sig',
         19: 'utf8sig', 20: 'ascii', 21: 'ASCII', 22: 'us-ascii',
         23: 'US_ASCII', 24: '646', 25: 'ansi_x3.4-1968', 26: 'ansi_x3_4_1968',
         27: 'ANSI_X3.4-1986', 28: 'cp367', 29: 'csascii', 30: 'ibm367',
         31: 'iso646-us', 32: 'iso-646.irv:1991', 33: 'iso.646.irv.1991',
         34: 'iso-ir-6', 35: 'us', 36: 'latin-1', 37: 'latin_1', 38: 'latin1',
         39: 'Latin-1', 40: 'L1', 41: 'latin', 42: 'iso-8859-1',
         43: 'iso8859-1', 44: 'ISO_8859-1', 45: 'iso_8859_1:1987',
         46: 'iso-8859-1-1987', 47: '8859', 48: 'cp819', 49: 'csisolatin1',
         50: 'ibm819', 51: 'iso8859', 52: 'iso-ir-100', 53: 'utf-16',
         54: 'utf16', 55: 'UTF_16', 56: 'u16', 57: 'utf-16-le', 58: 'utf-16le',
         59: 'UTF-16LE', 60: 'utf_16_le', 61: 'utf 16 le',
         62: 'unicodelittleunmarked', 63: 'utf-16-be', 64: 'UTF-16BE',
         65: 'UnicodeBigUnmarked', 66: 'utf16be', 67: 'utf-32', 68: 'utf32',
         69: 'u32', 70: 'utf-32-le', 71: 'UTF-32LE', 72: 'utf-32-be',
         73: 'utf-32be', 74: 'utf32le', 75: 'utf-7', 76: 'utf7', 77: 'U7',
         78: 'unicode-1-1-utf-7', 79: 'unicode-escape', 80: 'unicode_escape',
         81: 'unicodeescape', 82: 'raw-unicode-escape',
         83: 'raw_unicode_escape', 84: 'rawunicodeescape', 85: 'charmap',
         86: 'undefined', 87: 'hex', 88: 'hex_codec', 89: 'base64',
         90: 'base_64', 91: 'base64_codec', 92: 'rot13', 93: 'rot_13',
         94: 'bz2', 95: 'bz2_codec', 96: 'zlib', 97: 'zip', 98: 'zlib_codec',
         99: 'uu', 100: 'uu_codec', 101: 'quopri', 102: 'quoted-printable',
         103: 'quotedprintable', 104: 'quopri_codec', 105: '', 106: ' ',
         107: '-', 108: '.', 109: '_', 110: 'nope', 111: 'utf-9',
         112: 'utf-8-', 113: 'utf-8x', 114: 'x-utf-8', 115: 'unicode_internal',
         116: 'mbcs', 117: 'aliases', 118: 'utf\xa08', 119: '\xfctf-8',
         120: 'utf-8\xe9', 121: 'UTF-16-LE ', 122: 'utf_16__le',
         123: 'utf-16-xe', 124: 'latin-2x', 125: 'ascii.', 126: '.ascii',
         127: 'as.cii', 128: 'u.8', 129: 'UTF\u20148', 130: '\U0001f600'}

i = 0
while i < len(NAMES):
    name = NAMES[i]
    print(ascii(name), encode('a\xe9\u20ac\U0001f600', name, 'replace'),
          decode(b'a\xc3\xa9+AGk-', name, 'replace'))
    i += 1

# Empty input is decoded without looking the encoding up, and a handler
# name is only looked at when there is an error.
print(decode(b'', 'nope', 'strict'), decode(b'', 'hex', 'nope'),
      decode(b'', 'undefined', 'strict'), decode(b'', 'utf-16', 'nope'))
print(encode('', 'nope', 'strict'), encode('', 'hex', 'strict'),
      encode('', 'undefined', 'strict'), encode('', 'ascii', 'nope'))
print(decode(b'abc', 'ascii', 'nope'), decode(b'ab\xff', 'ascii', 'nope'))
print(encode('abc', 'ascii', 'nope'), encode('ab\xe9', 'ascii', 'nope'))
print(encode('abc', 'utf-16', 'nope'), encode('ab\ud800', 'utf-16', 'nope'))
print(encode('abc', 'utf-7', 'nope'), encode('\ud800', 'utf-7', 'nope'))
print(decode(b'a\xff', 'utf-8', 'xmlcharrefreplace'))
print(decode(b'a\xff', 'ascii', 'namereplace'))
print(encode('abc', 'ascii', 'namereplace'))

# An encoding or handler name with a lone surrogate cannot be passed on.
print(decode(b'', 'bo\ud800', 'strict'), decode(b'abc', 'utf-8', '\udc80'))
print(encode('', 'bo\ud800', 'strict'), encode('abc', 'utf-8', '\udc80'))
print(decode(b'', 'utf-8', 'strict\x00'), encode('\xe9', 'ascii', ''))
