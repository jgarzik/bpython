"""Large Decimal powers and exact reciprocal signals."""
import decimal as d

c = d.Context(prec=9, Emin=-999999999, Emax=999999999, traps=[])
for args in (("10", "-77"), ("10", "-22"), ("2", "-4"), ("2", "-45"),
             ("1.23E+123456791", "10123898", "17291065"),
             ("-1.23E+123456791", "11", "-31"), ("NaN7", "NaN5", "sNaN3"),
             ("-2", "3", "4"), ("1.5", "3", "4"), ("1", "3", "1E+99"),
             ("0.1", "999999999"), ("1", "999999999"),
             ("2.0", "5"), ("0.5", "-40"), ("2", "0.5")):
    c.clear_flags()
    print(args, c.power(*map(d.Decimal, args)),
          sorted(k.__name__ for k, v in c.flags.items() if v))

for mode in (d.ROUND_DOWN, d.ROUND_UP, d.ROUND_FLOOR, d.ROUND_CEILING):
    c = d.Context(prec=7, Emin=-95, Emax=99, rounding=mode, traps=[])
    for x in ("0.0", "-0.0"):
        print(mode, c.minus(d.Decimal(x)))
    for x, y in (("0.7", "3.3"), ("17", "81.27116"), ("0.9999999", "1E-10"),
                 ("9.9E999999999", "999999999"), ("1E-999999999", "999999999")):
        c.clear_flags()
        print(mode, x, y, c.power(d.Decimal(x), d.Decimal(y)),
              sorted(k.__name__ for k, v in c.flags.items() if v))
