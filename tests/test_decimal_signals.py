"""Only construction accepts lists of decimal signals."""
import decimal as d


def signal_state(context, key):
    return sorted(cls.__name__ for cls, enabled in getattr(context, key).items()
                  if enabled)


for key in ("flags", "traps"):
    original = d.Context(flags=[d.Rounded], traps=[d.Inexact])
    for value in ([], [d.Clamped], [object], (), {}, original.flags,
                  dict(original.traps), None):
        for mode in ("Context", "localcontext", "setattr"):
            try:
                if mode == "Context":
                    ctx = d.Context(**{key: value})
                elif mode == "localcontext":
                    with d.localcontext(**{key: value}) as ctx:
                        pass
                else:
                    ctx = original.copy()
                    setattr(ctx, key, value)
                print(key, mode, signal_state(ctx, key))
            except (KeyError, TypeError) as error:
                print(key, mode, type(error).__name__)

for name in sorted(key for key in vars(d) if key.startswith("ROUND_")):
    value = getattr(d, name)
    ctx = d.Context(rounding=value)
    print(name, ctx.rounding is value, ctx.__reduce__()[1][1] is value)
