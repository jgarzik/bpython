"""Native instance storage must be aligned for C long double fields."""
from ctypes import alignment, c_longdouble
from c_types import from_spec, spec

groups = []
for width in range(32, 256, 16):
    cls = from_spec(spec("native.Aligned", basicsize=width))
    groups.append([cls() for _ in range(50)])
print(all(id(obj) % alignment(c_longdouble) == 0
          for group in groups for obj in group))
