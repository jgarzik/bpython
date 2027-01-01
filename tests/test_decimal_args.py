"""Decimal argument binding and ssize_t conversion."""
import decimal as d
import sys

x = d.Decimal("1.23")
for fn, args, kwargs in (
    (x.fma, (1, 2, None), dict(context=None)),
    (x.fma, (1, 2), dict(other=3)),
    (x.fma, (), dict(other=1, third=2)),
    (x.quantize, (1, None), dict(rounding=None)),
    (x.quantize, (1,), dict(exp=2)),
    (x.quantize, (), dict(exp=1, rounding=d.ROUND_UP)),
    (x.to_integral_value, (None,), dict(rounding=None)),
    (x.compare, (1,), dict(other=1)),
    (x.compare, (), dict(other=1)),
    (x.sqrt, (None,), dict(context=None)),
    (x.__round__, (sys.maxsize + 1,), {}),
    (x.__round__, (-sys.maxsize - 2,), {}),
    (x.__round__, (-sys.maxsize - 1,), {}),
):
    try:
        print(fn(*args, **kwargs))
    except (TypeError, OverflowError, d.InvalidOperation) as exc:
        print(type(exc).__name__)
