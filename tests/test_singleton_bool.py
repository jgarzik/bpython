"""The truth of the singletons, by operator and by method."""
import sys
import warnings

warnings.simplefilter("always")
for v in None, NotImplemented, ...:
    tp = type(v)
    names = sorted(vars(tp))
    if (v is ... and sys.implementation.name == "cpython"
            and sys.version_info < (3, 12, 5)):
        names.remove("__getattribute__")
    print(tp.__name__, "__bool__" in vars(tp), names)

# gh-117482 changed which types expose inherited slot wrappers.
if sys.implementation.name != "cpython" or sys.version_info >= (3, 12, 5):
    for tp in (type(...), str, float, frozenset):
        assert tp.__getattribute__ is object.__getattribute__
    for tp in (int, complex, dict, bytes, set):
        assert "__getattribute__" in vars(tp)


for ask in (lambda: bool(NotImplemented), lambda: not NotImplemented,
            lambda: NotImplemented.__bool__(),
            lambda: type(NotImplemented).__bool__(NotImplemented)):
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        print(ask(), [(w.category.__name__, str(w.message)) for w in caught])
warnings.simplefilter("error")
try:
    NotImplemented.__bool__()
except DeprecationWarning as e:
    print("raised", e)
print(None.__bool__())
