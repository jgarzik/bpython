"""Decimal fused multiply-add diagnostics and next_toward boundaries."""
import decimal as d

for clamp in (0, 1):
    c = d.Context(prec=3, Emin=-2, Emax=2, clamp=clamp, traps=[])
    for args in (("NaN7", "NaN5", "sNaN3"), ("sNaN7", "NaN5", "sNaN3"),
                 ("NaN7", "sNaN5", "sNaN3"), ("NaN7", "NaN5", "NaN3"),
                 ("0", "Inf", "NaN42"), ("-Inf", "0", "-sNaN42"),
                 ("1", "2", "-NaN12345"), ("1", "2", "-sNaN12345"),
                 ("Inf", "1", "-Inf"), ("Inf", "1", "-NaN12345")):
        c.clear_flags()
        print(args, c.fma(*map(d.Decimal, args)),
              sorted(k.__name__ for k, v in c.flags.items() if v))

    for x, y in (("1E-4", "-Inf"), ("-1E-4", "Inf"), ("1E-9", "0"),
                 ("0", "-0"), ("0", "1"), ("999", "Inf"), ("Inf", "0")):
        c.clear_flags()
        print(x, y, c.next_toward(d.Decimal(x), d.Decimal(y)),
              sorted(k.__name__ for k, v in c.flags.items() if v))

# A wide precision can put the top stored exponent below Emin.
c = d.Context(prec=24, Emin=-9, Emax=9, clamp=1, traps=[])
for x in ("1E-10", "1E-14", "1E-15", "-0E-10"):
    c.clear_flags()
    print(x, c.create_decimal(x),
          sorted(k.__name__ for k, v in c.flags.items() if v))

c = d.Context(prec=3, Emin=-2, Emax=2, traps=[])
for x in ("NaN12345", "-sNaN12345"):
    for op in (c.plus, c.minus, c.abs, c.sqrt, c.normalize, c.to_integral,
               c.exp, c.ln, c.logb, c.log10, c.next_plus, c.next_minus):
        c.clear_flags()
        print(x, op(d.Decimal(x)),
              sorted(k.__name__ for k, v in c.flags.items() if v))
