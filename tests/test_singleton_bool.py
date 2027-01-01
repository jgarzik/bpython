"""The truth of the singletons, by operator and by method."""
import warnings

warnings.simplefilter("always")
for v in None, NotImplemented, ...:
    tp = type(v)
    print(tp.__name__, "__bool__" in vars(tp), sorted(vars(tp)))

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
