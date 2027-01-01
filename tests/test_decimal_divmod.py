"""Only requested Decimal results can signal rounding or underflow."""
import decimal as d

c = d.Context(prec=4, Emin=-9, Emax=9, traps=[])
for x, y in (("1.000E-11", "1"), ("1.23456", "Infinity"),
             ("-0E-16", "1"), ("-1E-19", "1"), ("12.3e2", "1000000.0"),
             ("12.3e2", "1000000"), ("1", "1E+999999999"),
             ("9876.54", "3"), ("2", "-0"), ("Infinity", "2")):
    for op in (c.divide_int, c.remainder, c.divmod, c.remainder_near):
        c.clear_flags()
        result = op(d.Decimal(x), d.Decimal(y))
        print(x, y, result, sorted(k.__name__ for k, v in c.flags.items() if v))

c = d.Context(prec=4, Emin=-1, Emax=1, traps=[])
for op in (c.divide_int, c.remainder, c.divmod):
    c.clear_flags()
    print(op(123, 1), sorted(k.__name__ for k, v in c.flags.items() if v))
