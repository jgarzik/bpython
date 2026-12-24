# The UTF-32 codecs, both ways, over pseudo-random input with every
# error handler: code units around the surrogates and U+10FFFF, every
# prefix of a well-formed sample, and text with lone surrogates.

R = {'seed': 3120003}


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

SOUP = '\x00\x00\x00\x00\x00\x01\x10\x11a\xd8\xdc\xdf\xfe\xff\xff\xfe'

decode_prefixes('utf-32', SAMPLE)
decode_prefixes('utf-32-le', SAMPLE)
decode_prefixes('utf-32-be', SAMPLE)
decode_sweep('utf-32', SOUP, 300, 13)
decode_sweep('utf-32-le', SOUP, 200, 12)
decode_sweep('UTF-32BE', SOUP, 200, 12)
decode_sweep('u32', SOUP, 30, 30)
decode_all('utf-32', '\xff\xfe\x00\x00')
decode_all('utf-32', '\x00\x00\xfe\xff')
decode_all('utf-32', '\xff\xfe\x00\x00\xff\xfe\x00\x00')
decode_all('utf-32', '\xff\xfe\x00')
decode_all('utf-32-le', '\xff\xfe\x00\x00a\x00\x00\x00')
decode_all('utf-32-be', '\x00\x00\xfe\xff\x00\x00\x00a')

encode_sweep('utf-32', TEXT, 150, 5)
encode_sweep('utf-32-le', TEXT, 150, 5)
encode_sweep('utf-32-be', TEXT, 150, 5)
encode_sweep('UTF_32', TEXT, 20, 16)
encode_all('utf-32', '')
encode_all('utf-32-le', '')
encode_all('utf-32-be', '')
