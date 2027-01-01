"""Copies and pickles by the facts of a type, not by its repr()."""
import copy
import decimal
import pickle


class Loud(type):
    def __repr__(cls):
        calls.append("repr")
        raise RuntimeError("repr of a class")


class Thing(metaclass=Loud):
    pass


calls = []
for protocol in range(6):
    assert pickle.loads(pickle.dumps(Thing, protocol)) is Thing
print(calls)
Thing.__qualname__ = "missing"
try:
    pickle.dumps(Thing)
except Exception as e:
    print(type(e).__name__, e)
print(calls)

flags = decimal.getcontext().flags
for make in copy.copy, pickle.dumps, lambda v: v.__reduce_ex__(2):
    try:
        print(make(flags))
    except TypeError as e:
        print("TypeError", e)
