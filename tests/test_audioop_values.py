"""audioop over random fragments, extreme samples and bad arguments."""
import random
import warnings

warnings.simplefilter("ignore", DeprecationWarning)
import audioop

rng = random.Random(12)


def attempt(name, *args):
    try:
        return getattr(audioop, name)(*args)
    except Exception as exc:
        return type(exc).__name__, str(exc)


def fragments(width):
    top = 1 << (8 * width - 1)
    ends = [0, top - 1, -top, -1, 1, top - 1, -top]
    yield b""
    yield b"".join(v.to_bytes(width, "little", signed=True) for v in ends)
    for size in (1, 2, 7, 40):
        yield rng.randbytes(size * width)


ONE = ("max minmax avg maxpp avgpp rms cross ulaw2lin lin2ulaw alaw2lin "
       "lin2alaw reverse byteswap").split()
for width in range(1, 5):
    for data in fragments(width):
        for name in ONE:
            print(name, width, attempt(name, data, width))
        for new_width in range(1, 5):
            print("lin2lin", attempt("lin2lin", data, width, new_width))
        for factor in (0, 1, -1, 0.5, 2.7, 1e300, float("inf"), float("nan")):
            print("mul", attempt("mul", data, width, factor))
            print("tomono", attempt("tomono", data, width, factor, 0.3))
            print("tostereo", attempt("tostereo", data, width, factor, 0.3))
        for bias in (0, 1, -1, 1000, 2**31 - 1, -(2**31)):
            print("bias", attempt("bias", data, width, bias))
        print("add", attempt("add", data, data[::-1], width))
        for index in (0, 1, -1, 6, 1000):
            print("getsample", attempt("getsample", data, width, index))
        for state in (None, (5, 3), (-32768, 88), (32767, 0)):
            print("lin2adpcm", attempt("lin2adpcm", data, width, state))
            print("adpcm2lin", attempt("adpcm2lin", data, width, state))

every_code = bytes(range(256))
for width in range(1, 5):
    print(audioop.ulaw2lin(every_code, width))
    print(audioop.alaw2lin(every_code, width))
every_sample = b"".join(
    v.to_bytes(2, "little", signed=True) for v in range(-32768, 32768, 5))
print(hash(audioop.lin2ulaw(every_sample, 2)) == hash(
    bytes(audioop.lin2ulaw(every_sample[i:i + 2], 2)[0]
          for i in range(0, len(every_sample), 2))))
print(audioop.lin2ulaw(every_sample, 2).hex())
print(audioop.lin2alaw(every_sample, 2).hex())

long = rng.randbytes(400)
for size in (0, 2, 6, 60, 400):
    part = long[100:100 + size]
    print("findfit", attempt("findfit", long, part))
    print("findfactor", attempt("findfactor", long[:len(part)], part))
    print("findmax", attempt("findmax", long, size // 2))

for width in range(1, 5):
    for channels in (1, 2, 3):
        data = rng.randbytes(12 * width * channels)
        for rates in ((8000, 8000), (8000, 11025), (44100, 8000), (1, 5)):
            for weights in ((), (3,), (4, 2)):
                args = (width, channels, *rates)
                out, state = audioop.ratecv(data, *args, None, *weights)
                print(out.hex(), state)
                print(audioop.ratecv(data, *args, state, *weights))

# Arguments.
for name in sorted(vars(audioop)):
    fn = getattr(audioop, name)
    if callable(fn) and name != "error" and name[0] != "_":
        print(name, fn.__text_signature__, fn.__doc__)
        for args in ((), (b"ab",), ("ab", 2), (b"ab", "2"), (b"abc", 2),
                     (b"ab", 5), (b"ab", 0), (b"ab", 2**40), (b"ab", 2, 2),
                     (b"ab", 2, "x"), (b"ab", 2, None), (b"ab", 2, (1,)),
                     (b"ab", 2, (1, 89)), (b"ab", 2, (2**15, 0)),
                     (b"ab", 2, (2**31, 0)), (b"ab", 2, ("a", 0)),
                     (b"ab", b"ab"), (b"abcd", b"ab"), (b"abc", b"ab"),
                     (b"ab", b"abcd"), (b"ab", b"abcd", 2),
                     (b"abcdef", 2, 1.0, 1.0), (b"ab", 2, 1.0, "z")):
            print(args, attempt(name, *args))
for args in ((2, 0, 1, 1, None), (2, 2**30, 1, 1, None), (2, 3, 1, 1, None),
             (2, 1, 0, 1, None), (2, 1, 1, -1, None), (2, 1, 1, 1, 5),
             (2, 1, 1, 1, (1,)), (2, 1, 1, 1, (1, [])), (2, 1, 1, 1, (1, ())),
             (2, 1, 1, 1, (1, (5,))), (2, 1, 1, 1, (1, ((5,),))),
             (2, 1, 1, 1, ("a", ((5, 5),))), (2, 1, 1, 1, (-1, ((5, 5),))),
             (2, 1, 1, 1, None, 0), (2, 1, 1, 1, None, 1, -1),
             (5, 1, 1, 1, None), (2, 1, 1, 1, None, 1, 1, 1)):
    print("ratecv", args, attempt("ratecv", b"abcdefgh", *args))
print(audioop.error, audioop.error.__mro__, audioop.__doc__)
