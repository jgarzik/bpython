# None, NotImplemented and Ellipsis, printing only text.
print(None, NotImplemented, Ellipsis, ...)
print(repr(None), repr(...), repr(NotImplemented))
print(type(None).__name__, type(NotImplemented).__name__, type(...).__name__)
print("same" if type(None)() is None else "different")
print("same" if type(...)() is ... else "different")
print("same" if type(NotImplemented)() is NotImplemented else "different")
print("falsy" if not None else "truthy")
print("truthy" if ... else "falsy")
try:
    type(None)(1)
except TypeError as e:
    print(e)
try:
    type(...)(1)
except TypeError as e:
    print(e)
print("constant" if hash(None) == hash(None) else "varies")
print(Ellipsis.__reduce__(), NotImplemented.__reduce__())
