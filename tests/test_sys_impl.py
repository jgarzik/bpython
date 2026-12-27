# sys.version_info (structseq), sys.implementation, and types.SimpleNamespace.
import sys

# sys.version_info structseq behavior.
vi = sys.version_info
print(vi.major, vi.minor, vi.releaselevel, vi.serial)
print(len(vi), vi[0], vi[1], vi[3], vi[4])
print(vi.n_fields, vi.n_sequence_fields, vi.n_unnamed_fields)
print(vi.__match_args__)
print(isinstance(vi, tuple), vi[:2] == (3, 12))
try:
    vi.major = 4
except AttributeError as e:
    print(e)

# sys.implementation shape (avoid printing implementation.name directly).
imp = sys.implementation
SN = type(imp)
print(SN.__name__, SN.__module__)
print(isinstance(imp.cache_tag, str) and imp.cache_tag.endswith("-312"),
      imp.version == sys.version_info,
      imp.hexversion == sys.hexversion)

# types.SimpleNamespace behavior.
ns = SN(a=1, b="two")
print(ns, ns.a, ns.b, ns.__dict__)
ns.c = [3]
print(ns.c)
del ns.b
print(ns)
print(SN(a=1, c=[3]) == ns, SN(a=1) == ns, SN() == {})
try:
    SN(1)
except TypeError as e:
    print(e)
try:
    hash(ns)
except TypeError as e:
    print(e)

# Self-referential repr.
cycle = SN()
cycle.me = cycle
print(repr(cycle))

# Subclassing SimpleNamespace.
class SubNS(SN):
    pass


sub = SubNS(x=10)
print(repr(sub), sub == SN(x=10))
print(ns.__reduce__()[0] is SN, ns.__reduce__()[1], ns.__reduce__()[2])
