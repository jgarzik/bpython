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
