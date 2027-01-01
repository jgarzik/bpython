"""Signed Decimal alignment at the single-limb boundary."""
import decimal as d

for prec in (3, 19, 40):
    c = d.Context(prec=prec, traps=[])
    for sign in ("", "-"):
        for gap in (0, 1, 18, 19, 20, 1000):
            for left in ("0", "1.25", "9999999999999999999"):
                a = d.Decimal(sign + left)
                b = d.Decimal(sign + "7E-" + str(gap))
                for x, y in ((a, b), (b, a), (a, b.copy_negate())):
                    c.clear_flags()
                    print(prec, x, y, c.add(x, y),
                          sorted(k.__name__ for k, v in c.flags.items() if v))
