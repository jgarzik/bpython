"""Propagated NaN payloads use the context precision and clamp."""
from decimal import Context, Decimal, InvalidOperation

for prec, clamp in [(7, 0), (3, 0), (3, 1), (1, 1)]:
    ctx = Context(prec=prec, clamp=clamp, traps=[])
    for name in ("compare", "compare_signal", "add", "multiply", "divide"):
        method = getattr(ctx, name)
        for a, b in [("1", "-NaN891287828"), ("sNaN192000", "NaN7"),
                     ("NaN12345", "-sNaN67890")]:
            ctx.clear_flags()
            x = method(Decimal(a), Decimal(b))
            print(name, x, x.as_tuple(), ctx.flags[InvalidOperation])
