"""Builtins carry a writable, deletable module attribute."""
import math

for f in (math.sin, [].append):
    initial = f.__module__
    print(initial)
    f.__module__ = "other.module"
    print(f.__module__)
    marker = object()
    f.__module__ = marker
    print(f.__module__ is marker)
    del f.__module__
    print(f.__module__)
    f.__module__ = initial
