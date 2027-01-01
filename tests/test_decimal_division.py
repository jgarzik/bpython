"""True division rounds once, including when the result is subnormal."""
import decimal as d

for mode in sorted(name for name in vars(d) if name.startswith("ROUND_")):
    c = d.Context(prec=3, Emin=-2, Emax=2, rounding=getattr(d, mode), traps=[])
    for x, y in (("1", "9900"), ("1.4501", "1000"), ("1.5499", "1000"),
                 ("0.009999", "1"), ("1", "Infinity"), ("0", "-Infinity"),
                 ("123000E-4", "1"), ("12350001E-6", "1"), ("5", "99999"),
                 ("101", "20"), ("1", "17"), ("9999", "10"), ("1", "8")):
        for sign in ("", "-"):
            c.clear_flags()
            result = c.divide(d.Decimal(sign + x), d.Decimal(y))
            print(mode, sign + x, y, result,
                  sorted(k.__name__ for k, v in c.flags.items() if v))

for prec in (18, 19, 27, 34, 37, 38):
    c = d.Context(prec=prec)
    print(prec, c.divide(1, 7), c.divide(1, 8))
