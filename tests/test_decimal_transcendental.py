"""Decimal precision near one and exceptional exponentiation results."""
import decimal as d

for prec in (9, 27, 34):
    c = d.Context(prec=prec, Emin=-383, Emax=384, traps=[])
    for op, args in ((c.exp, ("-1000",)), (c.exp, ("-Infinity",)),
                     (c.ln, ("0.999999910000004049999878500",)),
                     (c.log10, ("0." + "9" * 32,)),
                     (c.ln, ("1." + "0" * 31 + "1",)),
                     (c.ln, ("0.1",)), (c.log10, ("0.2",)),
                     (c.power, ("10", "22")), (c.power, ("1", "0.5")),
                     (c.power, ("1", "Infinity")),
                     (c.power, ("-2", "Infinity")),
                     (c.power, ("0", "-1")), (c.power, ("-0", "-3")),
                     (c.power, ("0", "0", "1")), (c.power, ("2", "-0", "3")),
                     (c.power, ("-2", "3", "4")), (c.power, ("-2", "3", "5"))):
        c.clear_flags()
        print(prec, args, op(*map(d.Decimal, args)),
              sorted(k.__name__ for k, v in c.flags.items() if v))
