"""Exercise context conversion, payload length and subclass initialization."""
from decimal import (Context, Decimal, DefaultContext, Inexact,
                     InvalidOperation, localcontext)


class Number(Decimal):
    def __init__(self, value):
        self.input_type = type(value)


for x in (42, 42.5):
    obj = Number.from_float(x)
    print(obj, type(obj), getattr(obj, "input_type", None))

for s in ("-NaN౨౪౦౦", "sNaN_١٢", "NaN000", "NaN_0", "1_2"):
    print(Decimal(s), Decimal(s).as_tuple())

for clamp in (0, 1):
    ctx = Context(prec=3, clamp=clamp)
    ctx.traps[InvalidOperation] = False
    for value in ("12_34", "NaN00", "NaN0123", "sNaN1234", Decimal("-NaN1234"),
                  "NaN١٢", "sNaN_1"):
        ctx.clear_flags()
        print(value, ctx.create_decimal(value), ctx.flags[InvalidOperation])

with localcontext() as current:
    current.prec = 9
    current.flags[Inexact] = True
    print(Context().prec, Context().flags[Inexact])
    DefaultContext.prec = 12
    DefaultContext.flags[Inexact] = True
    print(Context().prec, Context().flags[Inexact])

for rounding in ("ROUND_HALF_EVEN", "ROUND_UP"):
    ctx = Context(prec=7, Emin=-999, Emax=999, rounding=rounding)
    for method in (ctx.create_decimal, ctx.sqrt):
        ctx.clear_flags()
        print(method(Decimal("1e-9999")))
        print(sorted(s.__name__ for s, active in ctx.flags.items() if active))
