"""Exact constructors enforce global limits independently of context."""
import decimal as d
import sys

for exp in (d.MAX_EMAX, d.MAX_EMAX + 1, d.MIN_ETINY, d.MIN_ETINY - 1,
            sys.maxsize, -sys.maxsize - 1):
    for digits in ("0", "1", "12"):
        for value in (digits + "E" + str(exp),
                      (0, tuple(map(int, digits)), exp)):
            try:
                print(d.Decimal(value).as_tuple())
            except d.InvalidOperation as exc:
                print(exc)

c = d.Context(prec=2, traps=[])
for value in ("10101", "10111", "21111", "100", "11"):
    a = d.Decimal(value)
    print(c.logical_and(a, 11), c.logical_or(a, 10),
          c.logical_xor(a, 11), c.logical_invert(a))

for exp in (sys.maxsize, -sys.maxsize - 1, sys.maxsize + 1, -sys.maxsize - 2):
    for digits in ((), (0, 1, 2)):
        c.clear_flags()
        try:
            print(c.create_decimal((1, digits, exp)),
                  sorted(k.__name__ for k, set_flag in c.flags.items()
                         if set_flag))
        except OverflowError:
            print("overflow")
