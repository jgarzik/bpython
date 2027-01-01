"""Override validation also applies to non-locale format codes."""
from decimal import Decimal

for opts in [
    {"decimal_point": ""},
    {"decimal_point": "abcde"},
    {"decimal_point": "xy", "thousands_sep": "!", "grouping": "\3\0"},
    {"thousands_sep": "¿¿¿"},
    {"grouping": "ÿ", "decimal_point": "."},
    {"grouping": [3, 0]},
    {"thousands_sep": "!"},
    None,
]:
    for code in ("g", "n", "", ",.1f"):
        try:
            print(Decimal("12345.6").__format__(code, opts))
        except Exception as exc:
            print(type(exc).__name__, exc)

# Grouping is a NUL-terminated byte sequence with native char limits.
for group in ("\3\0ÿ", "\177\1", "ÿ", "\3\177"):
    options = dict(decimal_point=".", thousands_sep="!", grouping=group)
    try:
        print(Decimal("1" * 205).__format__("n", options))
    except ValueError as error:
        print(error)
