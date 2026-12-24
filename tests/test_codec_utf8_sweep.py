# The UTF-8 codec, both ways, over pseudo-random input with every error
# handler: byte soup weighted towards lead and continuation bytes, every
# prefix of a well-formed sample, and text with lone surrogates.

R = {'seed': 3120001}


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

SOUP = ('aZ\x00\x7f\x80\x8f\x90\x9f\xa0\xbf\xc0\xc1\xc2\xdf\xe0\xe1\xec\xed'
        '\xee\xef\xf0\xf1\xf3\xf4\xf5\xf8\xfe\xff\x80\xbf\x80\xbf')
SIG = '\xef\xbb\xbf'

decode_prefixes('utf-8', SAMPLE)
decode_prefixes('utf-8-sig', SAMPLE)
decode_sweep('utf-8', SOUP, 500, 7)
decode_sweep('UTF8', SOUP, 60, 20)
decode_sweep('utf-8-sig', SOUP, 60, 6)
i = 0
while i < 60:
    decode_all('utf_8_sig', SIG + pick(SOUP, 5))
    i += 1
decode_all('utf-8-sig', SIG)
decode_all('utf-8-sig', SIG + SIG + 'a')
decode_all('utf-8', SIG + 'a')
decode_all('utf-8', 'plain text, long enough to cover whole words' + '\xff')

encode_sweep('utf-8', TEXT, 300, 6)
encode_sweep('U8', TEXT, 40, 16)
encode_sweep('utf-8-sig', TEXT, 60, 5)
encode_all('utf-8', '')
encode_all('utf-8-sig', '')
encode_all('utf-8', 'plain text, long enough to cover whole words')

# The default encoding and handler.
print(ascii(str('h\xe9llo \u20ac \U0001f600'.encode(), 'latin-1')))
print(ascii(str(b'h\xc3\xa9llo \xe2\x82\xac \xf0\x9f\x98\x80', 'utf-8')))
print(ascii(str(b'h\xc3\xa9llo', encoding='utf-8')))
print(ascii(str(b'h\xc3\xa9\xff', errors='replace')))
print(ascii(str('a\udc80'.encode(errors='surrogateescape'), 'latin-1')))
try:
    '\ud800'.encode()
except UnicodeEncodeError as e:
    print(type(e).__name__, isinstance(e, ValueError))
try:
    str(b'\xff', 'utf-8')
except UnicodeDecodeError as e:
    print(type(e).__name__, isinstance(e, UnicodeError))
