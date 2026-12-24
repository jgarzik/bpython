# The unicode_escape and raw_unicode_escape codecs, both ways, over
# pseudo-random input with every error handler: escapes of every kind,
# whole, truncated and out of range. A well-formed \N{name} escape is
# left out: bpython has no table of character names.

R = {'seed': 3120012}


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

TOKENS = {0: '\\', 1: '\\\\', 2: 'x', 3: 'u', 4: 'U', 5: 'N', 6: '{',
          7: '0', 8: '1', 9: '7', 10: '8', 11: '9', 12: 'a', 13: 'f',
          14: 'F', 15: 'g', 16: '\n', 17: "'", 18: '"', 19: '\x80',
          20: '\xe9', 21: '\xff', 22: '\\x41', 23: '\\u20ac',
          24: '\\U0001f600', 25: '\\U00110000', 26: '\\Uffffffff',
          27: '\\ud800', 28: '\\N{}', 29: '\\N{', 30: '\\N', 31: '\\777',
          32: '\\400', 33: '\\8', 34: '\\q', 35: '\\t', 36: '\\\n',
          37: '\\x4', 38: '\\u12', 39: '\\U0001f6', 40: '\\xg0',
          41: '\\u12g4', 42: 'A', 43: '\\b\\f\\v\\r\\n\\a', 44: '\\"\\\''}


def tokens(most):
    s = ''
    n = rnd(most + 1)
    while n > 0:
        s = s + TOKENS[rnd(len(TOKENS))]
        n -= 1
    return s


def token_sweep(encoding, count, most):
    i = 0
    while i < count:
        decode_all(encoding, tokens(most))
        i += 1


i = 0
while i < len(TOKENS):
    decode_all('unicode-escape', TOKENS[i])
    decode_all('unicode-escape', TOKENS[i] + 'z')
    decode_all('raw-unicode-escape', TOKENS[i])
    decode_all('raw-unicode-escape', 'z' + TOKENS[i])
    i += 1
token_sweep('unicode-escape', 400, 6)
token_sweep('unicode_escape', 30, 20)
token_sweep('raw-unicode-escape', 400, 6)
token_sweep('RAW_UNICODE_ESCAPE', 30, 20)

ESCAPED = TEXT + '\t\n\r\x1f\'"'
encode_sweep('unicode-escape', ESCAPED, 200, 6)
encode_sweep('raw-unicode-escape', ESCAPED, 200, 6)
encode_all('unicode-escape', '')
encode_all('raw-unicode-escape', '')
i = 0
whole = ''
while i < len(ESCAPED):
    whole = whole + ESCAPED[i]
    i += 1
encode_all('unicode-escape', whole)
encode_all('raw-unicode-escape', whole)
