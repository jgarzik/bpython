"""Decimal's numeric ABC and per-context signal mappings."""
import decimal as d
import gc
import inspect
import numbers

print(issubclass(d.Decimal, numbers.Number))
print(isinstance(d.Decimal(1), numbers.Real))
for attr in ("flags", "traps"):
    ctx = d.Context(flags=[], traps=[])
    signal = getattr(ctx, attr)
    print(signal is getattr(ctx, attr))
    signal[d.Clamped] = True
    other = ctx.copy()
    setattr(ctx, attr, d.Context(flags=[]).flags)
    print(signal[d.Clamped], getattr(other, attr)[d.Clamped])
    del ctx
    gc.collect()
    print(signal[d.Clamped])


def cycle():
    import weakref

    class Context(d.Context):
        pass

    ctx = Context()
    ctx.flags[d.Clamped] = True
    ctx.traps[d.Clamped] = True
    return weakref.ref(ctx)


ref = cycle()
gc.collect()
print(ref() is None)
for name in ("Context", "Decimal", "getcontext", "setcontext", "localcontext"):
    obj = getattr(d, name)
    try:
        print(name, inspect.signature(obj))
    except ValueError as exc:
        print(exc)
