"""String append must preserve aliases, hashes, widths and subclass calls."""


class S(str):
    def __radd__(self, left):
        return "called"


def extend(ch):
    value = ""
    saved = []
    for i in range(500):
        if i % 100 == 0:
            saved.append(value)
        value += ch
    print([s == ch * (i * 100) for i, s in enumerate(saved)])
    hashed = {value: 1}
    value += "x"
    print(hashed[ch * 500], value == ch * 500 + "x")
    value += value
    print(value == (ch * 500 + "x") * 2)
    value += S("other")
    print(value)


for char in ("x", "é", "漢", "🐍"):
    extend(char)
