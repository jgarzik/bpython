"""Round once at Etiny and retain signals on a carry into normal range."""
import decimal as d

for mode in sorted(name for name in vars(d) if name.startswith("ROUND_")):
    c = d.Context(prec=3, Emin=-2, Emax=2, rounding=getattr(d, mode), traps=[])
    for sign in ("", "-"):
        for text in ("0E-90", "1E-90", "5E-5", "9.99E-5", "1.000E-4",
                     "1.4501E-3", "1.5499E-3", "9.949E-3", "9.999E-3",
                     "1.000E-2", "9.999E+2"):
            x = d.Decimal(sign + text)
            for op in (c.create_decimal, c.plus):
                c.clear_flags()
                print(mode, x, op(x),
                      sorted(k.__name__ for k, v in c.flags.items() if v))
