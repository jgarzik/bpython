"""Check Argument Clinic signatures on built-ins and bound methods."""

import inspect

for obj in (
    abs,
    print,
    round,
    float,
    complex,
    list,
    list.__new__,
    str.isprintable,
    list.append,
    [].append,
    dict.get,
    {}.get,
    bytes.fromhex,
    float.__getformat__,
):
    print(obj.__name__, obj.__text_signature__)
    try:
        print(inspect.signature(obj))
    except (TypeError, ValueError) as exc:
        print(type(exc).__name__)
