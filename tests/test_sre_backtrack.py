"""Compare capture spans and lastindex after retries and zero-width matches."""

import re


def captures(match):
    if match is None:
        return None
    return match.regs, match.groups(), match.lastindex


cases = (
    # Greedy and lazy single-character repeats retry different tails.
    (r"a{1,5}a(a)b", "aaaab"),
    (r"a+(a+b)", "aaaab"),
    (r"a{1,4}?(a)b", "aaaab"),
    (r"a{1,2}?(a)b", "aaaab"),
    (r"a++(a)b", "aaaab"),
    # A failed alternative must release captures before the next attempt.
    (r"((a)b|a)+b", "aab"),
    (r"((a)b|a)+?b", "aab"),
    (r"((a)?b){2,4}b", "abbb"),
    (r"((a)?b){2,4}?b", "abbb"),
    (r"((a|ab)+?)(b+)c", "abbbc"),
    (r"((a|ab)*)ab", "aabab"),
    (r"((a)?)*b", "aab"),
    (r"((a)?)*?b", "aab"),
    (r"((a)?)*+b", "aab"),
    (r"(ab){2,3}+c", "ababc"),
    (r"(ab){2,3}+c", "abc"),
    (r"(ab){0}+c", "c"),
    # Assertions restore the input cursor, atomic groups commit it.
    (r"(?=(a+))\1b", "aaab"),
    (r"(?:(?=(a))a|b)+c", "abac"),
    (r"(?:(?!(a)c)(a|b))+c", "abbc"),
    (r"(?:(?!(a))b|a)+", "aba"),
    (r"(?!(a+))a|(a+)", "aaa"),
    (r"(?<=a)b|(?<!a)(b)", "b"),
    (r"(?>a(b)|a)b", "ab"),
    (r"(?>a(b)|a)b", "abb"),
)
for pattern, text in cases:
    print(pattern, captures(re.fullmatch(pattern, text)))
    print(captures(re.fullmatch(pattern.encode(), text.encode())))

for pattern in (r"(a?)*", r"(a?)*?", r"(a?)*+", r"(?<=(a))(b)"):
    print(pattern, [captures(m) for m in re.finditer(pattern, "aab")])

# Repeat depth must use the matcher stack even with nested assertions.
match = re.fullmatch(r"(?:(?=a)(a))+b", "a" * 20000 + "b")
print(captures(match))

# One positional subject must use the same bounds as the keyword form.
pattern = re.compile(r"(?=(\w+))([a-z]+)(?:_(\w+))*:(\d+)$")
subject = "start_of_line:4742"
for method in (pattern.match, pattern.fullmatch, pattern.search):
    print(captures(method(subject)))
    print(captures(method(string=subject)))
    print(captures(method(subject, 0, len(subject))))
    print(captures(method(subject, endpos=5)))
print(pattern.findall(subject), pattern.findall(string=subject))
print([captures(m) for m in pattern.finditer(subject)])
print([captures(m) for m in pattern.finditer(string=subject)])
