# The ASCII, Latin-1 and charmap codecs, both ways, over pseudo-random
# input with every error handler.

R = {'seed': 3120004}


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

SOUP = 'aZ09 \x00\x7f\x80\x81\xa0\xe9\xfe\xff'

decode_sweep('ascii', SOUP, 300, 8)
decode_sweep('US-ASCII', SOUP, 40, 24)
decode_sweep('646', SOUP, 20, 6)
decode_sweep('latin-1', SOUP, 100, 8)
decode_sweep('iso-8859-1', SOUP, 20, 24)
decode_sweep('L1', SOUP, 20, 6)
decode_sweep('charmap', SOUP, 40, 8)
decode_all('ascii', 'plain text, long enough to cover whole words\x80')
decode_all('latin-1', 'plain text, long enough to cover whole words\x80')

encode_sweep('ascii', TEXT, 300, 6)
encode_sweep('us-ascii', TEXT, 30, 16)
encode_sweep('latin-1', TEXT, 300, 6)
encode_sweep('iso8859-1', TEXT, 30, 16)
encode_sweep('cp819', TEXT, 30, 6)
encode_sweep('charmap', TEXT, 60, 6)
NARROW = 'a\x7f\x80\xe9\xff'
encode_sweep('ascii', NARROW, 60, 8)
encode_sweep('latin-1', NARROW, 60, 8)
encode_all('ascii', '')
encode_all('latin-1', '')
encode_all('ascii', 'plain text, long enough to cover whole words\xe9')
encode_all('latin-1', 'plain text, long enough to cover whole words\u20ac')
