"""Decimal formatting preserves scale, NaN payloads and grouping."""
from decimal import Decimal

for value, fmt in [
    ("0E-15", ".6e"), ("-0", "z.1E"), ("0E1", "f"), ("0E-1", "%"),
    ("-NaN123", "f"), ("sNaN1234567", ",%"), ("inf", "<^+15.20%"),
    ("-inf", "\x00=10"), ("123456", "08,"), ("1234.56", "011,"),
    ("123456", "🐍^10"), ("-0.00", ".2E"),
]:
    print(repr(format(Decimal(value), fmt)))

for point, sep, groups in [(".", ",", "\3\0"), ("¿", "´", "\3\3\0"),
                           ("&", "-", "\1\4\2\x7f")]:
    override = dict(decimal_point=point, thousands_sep=sep, grouping=groups)
    for value, fmt in [("123456789", "n"), ("123456789", ".6n"),
                       ("123456", "010n"), ("-1.5", "020n")]:
        print(Decimal(value).__format__(fmt, override))
