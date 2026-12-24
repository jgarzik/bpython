# The UTF-7 codec, both ways, over pseudo-random input with every error
# handler: shift sequences cut short, with bad padding and with broken
# surrogate pairs, and text that needs every kind of shift.

R = {'seed': 3120007}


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

SOUP = '+-+-/AZaz09 ~\\\x80\xff=,!.2D3eGkgBQwx\n'
B64 = 'AQgw/+019azDd2D3e'
TAIL = {0: '', 1: '-', 2: 'x', 3: '\xff', 4: '-a', 5: '+', 6: '.'}

decode_prefixes('utf-7', SAMPLE + '+~\\ end')
decode_sweep('utf-7', SOUP, 400, 9)
decode_sweep('UTF7', SOUP, 40, 24)
i = 0
while i < 300:
    decode_all('utf-7', '+' + pick(B64, 11) + TAIL[rnd(len(TAIL))])
    i += 1
i = 0
while i < 100:
    decode_all('utf-7', pick(SOUP, 3) + '+' + pick(B64, 8) + pick(SOUP, 3))
    i += 1

encode_sweep('utf-7', TEXT, 300, 6)
encode_sweep('u7', TEXT + ' !#$%&*;<=>@[]^_`{|}\'(),./:?\t\r\n', 100, 12)
encode_all('utf-7', '')
encode_all('utf-7', 'Hi Mom -\u263a-!')
encode_all('utf-7', '\u65e5\u672c\u8a9e')
encode_all('utf-7', 'A\u2262\u0391.')
