"""Small exact results must not allocate up to the context precision."""
import decimal as d

D = d.Decimal
ctx = d.Context(prec=d.MAX_PREC, Emin=d.MIN_EMIN, Emax=d.MAX_EMAX)
with d.localcontext(ctx) as c:
    for value in ("4", "40E9", "4.00", "0.0400"):
        print(D(value).sqrt())
    for a, b in (("4", "2"), ("4.000", "2"), ("1", "400"), ("3", "6")):
        print(D(a) / D(b))
    print(D("400") ** -1)
    print([name.__name__ for name, active in c.flags.items() if active])

for a, b in (("1", "1E+999999999"), ("-1", "1E+999999999"),
             ("1", "100.00"), ("6", "10")):
    print(D(a).remainder_near(D(b)))

# Exercise bit-length estimates on either side of every decimal boundary
# through the 1024-bit cutoff and into the general conversion path.
for power in range(312):
    for delta in (-1, 0, 1):
        value = 10 ** power + delta
        assert D(value).adjusted() == len(str(value)) - 1
for bits in range(1, 1027):
    value = 1 << bits
    for n in (value - 1, value):
        assert D(n).adjusted() == len(str(n)) - 1
