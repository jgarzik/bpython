"""What sys.getrefcount counts: the references, the argument included."""
import sys
from sys import getrefcount


class Holder:
    pass


value = object()
print("global", getrefcount(value), sys.getrefcount(value))
print("temporary", getrefcount(object()), getrefcount([]))
holder = Holder()
holder.value = object()
print("attribute", getrefcount(holder.value))
items = [value, value]
print("in a list", getrefcount(value), getrefcount(items[0]))
items.clear()
print("cleared", getrefcount(value))


def in_function(parameter):
    local = object()
    kept = [local]
    return getrefcount(local), getrefcount(kept), getrefcount(parameter)


print("locals", in_function(object()))
print("immortal", getrefcount(None) == getrefcount(5) == getrefcount(True))
