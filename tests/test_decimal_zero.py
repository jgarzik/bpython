"""Preserve signed zero and context limits when changing exponents."""
import decimal as d

for clamp in (0, 1):
    c = d.Context(prec=4, Emax=9, Emin=-9, clamp=clamp, traps=[])
    for value in ("0.0", "-0.00", "0E+1", "-0E+2", "0E-8", "0E-9",
                  "0E-10", "0E+8", "0E+9", "1E+9", "9990E+6"):
        a = d.Decimal(value)
        print(a.to_eng_string())
        for method in (c.normalize, c.to_integral_exact):
            c.clear_flags()
            print(method(a), sorted(k.__name__ for k, v in c.flags.items() if v))
        for exp in (-12, -1, 0, 6, 9):
            c.clear_flags()
            q = c.quantize(a, d.Decimal((0, (1,), exp)))
            print(q, sorted(k.__name__ for k, v in c.flags.items() if v))
