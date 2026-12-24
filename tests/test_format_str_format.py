# `str.format` and `str.format_map`: literal text and brace escapes,
# field numbering, lookups by position, keyword, attribute and index,
# conversions, nested specs, and the text of every error.


def show(e):
    return type(e).__name__ + ": " + str(e)


class Point:
    def __init__(self, x, y):
        self.x = x
        self.y = y
        self.items = {"k": "item-k", 0: "item-0", "0": "item-str0",
                      "a b": "spaced", "]": "bracket", -1: "minus",
                      "-1": "str-minus"}

    def __repr__(self):
        return "Point(" + repr(self.x) + ", " + repr(self.y) + ")"

    def __str__(self):
        return "<" + str(self.x) + "," + str(self.y) + ">"


class Echo:
    def __format__(self, spec):
        return "E[" + spec + "]"


class Loud:
    def __repr__(self):
        return "r\xe9pr\u20ac"

    def __str__(self):
        return "str"

    def __format__(self, spec):
        return "format:" + spec


class Indexed:
    def __getitem__(self, key):
        return type(key).__name__ + ":" + repr(key)


class Grumpy:
    def __getitem__(self, key):
        raise LookupError("no " + repr(key))

    def __getattr__(self, name):
        raise AttributeError("no attribute " + name)


POINT = Point(3, "four")
NESTED = Point(Point(1, 2), {"in": Point(5, 6)})
KEYS = {"name": "N", "width": 7, "p": POINT, "fill": "*", "spec": ">6",
        "e": Echo(), "n": NESTED, "0": "kw-zero", "a.b": "dotted",
        "a[b": "bracketed", "": "empty-name", " ": "space-name",
        "caf\xe9": "accent", "x!r": "bang", "d": {"k": "dv", 1: "int-one",
                                                 "1": "str-one"},
        "s": "text", "i": Indexed(), "g": Grumpy(), "num": 1234567,
        "prec": 3, "one": 1, "typ": "x", "loud": Loud()}


def run(tmpl):
    try:
        return repr(tmpl.format("zero", 1, POINT, "three", Echo(), -5,
                                name="N", width=7, p=POINT, fill="*",
                                spec=">6", e=Echo(), n=NESTED, d=KEYS["d"],
                                s="text", i=Indexed(), g=Grumpy(),
                                num=1234567, prec=3, one=1, typ="x",
                                loud=Loud()))
    except Exception as e:
        return show(e)


def run_map(tmpl):
    try:
        return repr(tmpl.format_map(KEYS))
    except Exception as e:
        return show(e)


TEMPLATES = {
    # literal text and escapes
    0: "", 1: "plain", 2: "{{", 3: "}}", 4: "{{}}", 5: "a{{b}}c", 6: "{{{0}}}",
    7: "{{{{", 8: "}}}}", 9: "{{0}}", 10: "{0}{{", 11: "}}{0}",
    12: "caf\xe9 {0} \u20ac {1} \U0001f600", 13: "{", 14: "}", 15: "a{",
    16: "a}", 17: "{a", 18: "}a", 19: "{}}", 20: "{{}", 21: "}{", 22: "{}{",
    23: "{}}{", 24: "{{{", 25: "}}}", 26: "{0}}", 27: "{ {",
    # numbering
    28: "{}", 29: "{} {}", 30: "{}{}{}{}{}{}", 31: "{}{}{}{}{}{}{}",
    32: "{0}", 33: "{1}{0}{1}", 34: "{5}", 35: "{6}", 36: "{0} {}",
    37: "{} {0}", 38: "{} {name} {}", 39: "{0} {name} {1}", 40: "{name} {}",
    41: "{name} {0}", 42: "{:} {:}", 43: "{!r} {!s}", 44: "{:>5} {0}",
    45: "{0:>5} {}", 46: "{00}", 47: "{01}", 48: "{0x1}", 49: "{1_0}",
    50: "{-1}", 51: "{+1}", 52: "{ 1}", 53: "{1 }", 54: "{1.0}", 55: "{9}",
    56: "{99999999999999999999}", 57: "{9223372036854775807}",
    58: "{9223372036854775808}", 59: "{\u0661}", 60: "{1e3}",
    # keywords
    61: "{name}", 62: "{name}{name}", 63: "{missing}", 64: "{Name}",
    65: "{na me}", 66: "{ name}", 67: "{name }", 68: "{caf\xe9}", 69: "{0x}",
    70: "{_}", 71: "{name:}", 72: "{name!s}", 73: "{name!r:>5}", 74: "{a-b}",
    75: "{'name'}", 76: "{None}", 77: "{*}", 78: "{\x00}",
    # attributes
    79: "{2.x}", 80: "{2.y}", 81: "{p.x}{p.y}", 82: "{n.x.y}", 83: "{2.z}",
    84: "{2.}", 85: "{2..x}", 86: "{.x}", 87: "{p.x.}", 88: "{2.x.real}",
    89: "{0.upper.__name__}", 90: "{p.__class__.__name__}", 91: "{2. x}",
    92: "{2.x }",
    93: "{name.missing}", 94: "{1.real}{1.imag}", 95: "{g.anything}",
    96: "{}.{}", 97: "{.real}", 98: "{p.x:>4}", 99: "{p.x!r:>4}",
    # indexing
    100: "{0[0]}", 101: "{0[3]}", 102: "{0[4]}", 103: "{0[-1]}",
    104: "{0[a]}", 105: "{0[]}", 106: "{0[}", 107: "{0[0}", 108: "{0[0]",
    109: "{0[0]x}", 110: "{0[0]]}", 111: "{0[0][0]}", 112: "{0[0].real}",
    113: "{d[k]}", 114: "{d[1]}", 115: "{d[missing]}", 116: "{d[ k]}",
    117: "{d[k ]}", 118: "{2.items[k]}", 119: "{2.items[0]}",
    120: "{2.items[a b]}", 121: "{2.items[-1]}", 122: "{2.items[00]}",
    123: "{p.items[k]!r:>10}", 124: "{n.y[in].x}", 125: "{n.y[in].y:03}",
    126: "{i[0]}", 127: "{i[12]}", 128: "{i[-3]}", 129: "{i[abc]}",
    130: "{i[1.5]}", 131: "{i[0x10]}", 132: "{i[ 1]}", 133: "{i[1 ]}",
    134: "{i[a.b]}", 135: "{i[a[b]}", 136: "{i[{]}", 137: "{i[}]}",
    138: "{i[:]}", 139: "{i[!]}", 140: "{i[!r]}", 141: "{i['q']}",
    142: "{i[99999999999999999999]}", 143: "{i[123456789012]}",
    144: "{g[1]}", 145: "{g[k]}", 146: "{[0]}", 147: "{[0]}{[1]}",
    148: "{s[1]}", 149: "{s[9]}", 150: "{s[x]}", 151: "{1[0]}",
    152: "{name[0]:>3}", 153: "{0[0]!r}", 154: "{0[\u0661]}",
    155: "{2.items[]]}", 156: "{0[0]0}", 157: "{0[0]!}", 158: "{i[\xe9]}",
    # conversions
    159: "{0!r}", 160: "{0!s}", 161: "{0!a}", 162: "{2!r}", 163: "{2!s}",
    164: "{loud!r}", 165: "{loud!s}", 166: "{loud!a}", 167: "{loud}",
    168: "{loud!r:>12}", 169: "{loud!a:.6}", 170: "{loud!s:x^9}",
    171: "{0!x}", 172: "{0!}", 173: "{0!", 174: "{0!r", 175: "{0!rx}",
    176: "{0!r }", 177: "{0! r}", 178: "{0!R}", 179: "{0!\xe9}",
    180: "{0!\u20ac}", 181: "{0!\x00}", 182: "{0!\x7f}", 183: "{0! }",
    184: "{0!!}", 185: "{0!:}", 186: "{0!}}", 187: "{0!{}", 188: "{0!r:",
    189: "{0!r:}", 190: "{0!r:>8", 191: "{!r}", 192: "{!r:>7}{!s:<7}|",
    193: "{name!a}", 194: "{4!r:x}", 195: "{4!s:5.2}", 196: "{0!\t}",
    197: "{0!~}", 198: "{0!\x80}", 199: "{0!\U0001f600}", 200: "{0!s!r}",
    # specs
    201: "{0:}", 202: "{0:>8}", 203: "{0:<8}|", 204: "{0:^8}|", 205: "{1:03}",
    206: "{1:+}", 207: "{num:,}", 208: "{num:_x}", 209: "{num:#b}",
    210: "{5:05}", 211: "{5:x}", 212: "{0:d}", 213: "{1:s}", 214: "{4:abc}",
    215: "{4:}", 216: "{4}", 217: "{e:a:b}", 218: "{e:!r}", 219: "{e::}",
    220: "{e:{{}}}", 221: "{e:}}", 222: "{e:{}", 223: "{e: }", 224: "{e:\n}",
    225: "{2:>12}", 226: "{2:x}", 227: "{0:\u20ac^9}", 228: "{0:{{^9}",
    229: "{0:}^9}", 230: "{e:[}", 231: "{e:]}", 232: "{e:.}", 233: "{e:a.b}",
    234: "{e:0[1]}",
    # nested fields
    235: "{0:{width}}|", 236: "{0:>{width}}", 237: "{0:{fill}^{width}}",
    238: "{0:{spec}}", 239: "{num:{fill}>{width},}", 240: "{0:{}}",
    241: "{:{}}", 242: "{:{}{}}", 243: "{0:{1}}", 244: "{0:{5}}",
    245: "{0:{width}.{prec}}", 246: "{num:{typ}}", 247: "{num:#{typ}}",
    248: "{0:{0:{0}}}", 249: "{0:{width:{prec}}}", 250: "{e:{name}}",
    251: "{e:{name!r}}", 252: "{e:{p.x}{p.y}}", 253: "{e:{d[k]}}",
    254: "{e:{0[0]}{missing}}", 255: "{e:{}", 256: "{e:{name}", 257: "{e:{",
    258: "{e:{}}}", 259: "{e:{{name}}}", 260: "{0:{width!r}}",
    261: "{0:{width:}}", 262: "{0:{width:d}}", 263: "{0:{width:03}}",
    264: "{0:>{width}}{1:<{width}}|", 265: "{:>{width}}{:<{width}}|",
    266: "{0:{9}}", 267: "{0:{name.x}}", 268: "{e:x{one}y{one}z}",
    269: "{0:{width}", 270: "{e:{one}{one:{one}}}", 271: "{e:{name:>{width}}}",
    # field names with odd characters
    272: "{a.b}", 273: "{a[b}", 274: "{x!r}", 275: "{0 }", 276: "{:}",
    277: "{!s}", 278: "{.}", 279: "{[}", 280: "{]}", 281: "{[]}", 282: "{]x}",
    283: "{0]}", 284: "{name]}", 285: "{0}{", 286: "{0.x[1]y}",
    287: "{0[1].}", 288: "{0[1][}", 289: "{0[1]]", 290: "{0[1]x", 291: "{0.",
    292: "{0[", 293: "{0:", 294: "{0!r:{", 295: "{0:{}", 296: "{{0:}",
    297: "{0:}}", 298: "{0.{}", 299: "{0[{]}", 300: "{0.x{}",
}

i = 0
while i < len(TEMPLATES):
    print(i, repr(TEMPLATES[i]), run(TEMPLATES[i]))
    i += 1

i = 0
while i < len(TEMPLATES):
    print("map", i, run_map(TEMPLATES[i]))
    i += 1


def call(tmpl, *args, **kwargs):
    try:
        return repr(tmpl.format(*args, **kwargs))
    except Exception as e:
        return show(e)


# With no arguments at all.
print(call(""), call("x"), call("{}"), call("{0}"), call("{a}"), call("{{}}"))
print(call("{}", 1), call("{}", 1, 2), call("{} {}", 1), call("{1}", 1))
print(call("{a}", a=1), call("{a}", b=1), call("{a}{b}", b="B", a="A"))
print(call("{0}{a}", 0, a=1), call("{}", a=1), call("{a}", 1))

# Every type through the empty spec and through a str spec.
print(call("{} {} {} {}", None, True, 12, "s"))
print(call("{:5}|{:<5}|{:5}|{:5}|", True, 12, "s", 2 ** 70))
print(call("{:>6}", None), call("{:d}", "s"), call("{:s}", 12))
print(call("{:x} {:o} {:b} {:c} {:n}", 255, 8, 5, 0x20AC, 77))
print(call("{0:{1}} {0:{2}} {0:{3}}", 255, "x", "#o", "08b"))
print(call("{:{}{}}", "x", "<", 5), call("{:{}}", 1, "{}"))
print(call("{!r:{}}", "q", 6), call("{0!r:{0}}", 9))

# Keyword names are looked up by equality, and keys keep their case.
print(call("{A}{a}", a=1, A=2), call("{\xe9}", **{"\xe9": "e-acute"}))
print(call("{if} {class}", **{"if": 1, "class": 2}))
print(call("{}", **{"": "empty"}), call("{ }", **{" ": "space"}))

# The receiver can be a str subclass, and the result is a plain str.


class Template(str):
    pass


RESULT = Template("{}-{name}").format(1, name=2)
print(RESULT, type(RESULT).__name__)
print(type("{}".format(Template("t"))).__name__)
print(str.format("{}{}", 1, 2), str.format_map("{a}", {"a": 1}))


# `format_map` takes any mapping and passes missing keys to it.
class Default(dict):
    def __missing__(self, key):
        return "<" + key + ">"


class Mapping:
    def __getitem__(self, key):
        if key == "boom":
            raise ValueError("boom raised")
        return key.upper()


def call_map(tmpl, mapping):
    try:
        return repr(tmpl.format_map(mapping))
    except Exception as e:
        return show(e)


print(call_map("{a} {b}", Default(a=1)), call_map("{a.real}", Default()))
print(call_map("{a} {bc!r:>6}", Mapping()), call_map("{boom}", Mapping()))
print(call_map("{}", {}), call_map("{0}", {}), call_map("{0}", {"0": 1}))
print(call_map("{0}", {0: 1}), call_map("{a}", {}), call_map("{a}", 5))
print(call_map("{a}", None), call_map("x", None), call_map("{{}}", 5))
print(call_map("{a[0]}{a[1]}", {"a": "xy"}), call_map("{a:{b}}", Mapping()))
print(call_map("{a:{}}", {"a": 1}), call_map("{a:{0}}", {"a": 1}))
print(call_map("{a", {}), call_map("}", {}), call_map("{a!z}", {"a": 1}))


def bad_call(*args):
    try:
        return repr(str.format_map(*args))
    except Exception as e:
        return show(e)


print(bad_call("x"), bad_call("x", {}, {}), bad_call(5, {}))

# Errors raised by the pieces come through untouched.
print(call("{0.x}", 5), call("{0[0]}", 5), call("{0[k]}", {}))
print(call("{0[1]}", {}), call("{0[5]}", "abc"), call("{0[k]}", "abc"))
print(call("{0[0]}", None), call("{0.missing}", None))
print(call("{:z}", 5), call("{:.2}", 5), call("{:,}", "s"), call("{:=}", "s"))
print(call("{:10000000000000000000}", 5), call("{:{}}", 5, "zz"))


class BadRepr:
    def __repr__(self):
        raise RuntimeError("repr failed")

    def __str__(self):
        return 5


print(call("{!r}", BadRepr()), call("{!s}", BadRepr()), call("{}", BadRepr()))
print(call("{:5}", BadRepr()), call("{!a}", BadRepr()))

# A long template keeps every piece in order.
LONG = ""
i = 0
while i < 300:
    LONG += "{" + str(i % 6) + ":>" + str(i % 4 + 1) + "}" + "{{" + str(i)
    i += 1
OUT = call(LONG, "a", "bb", 3, -4, "e", True)
print(len(OUT), OUT)
