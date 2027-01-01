"""An extension that is compiled against the headers of CPython 3.12."""
import gc
import os
import subprocess
import tempfile
import weakref
from importlib.machinery import ExtensionFileLoader
from importlib.util import module_from_spec, spec_from_loader

SOURCE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ffi",
                      "sublist.c")
with tempfile.TemporaryDirectory() as folder:
    file = os.path.join(folder, "sublist.so")
    subprocess.run(["cc", "-O2", "-Wall", "-Wextra", "-Werror", "-shared",
                    "-fPIC", "-I/usr/include/python3.12", "-o", file, SOURCE],
                   check=True)
    loader = ExtensionFileLoader("sublist", file)
    sublist = module_from_spec(spec_from_loader("sublist", loader))
    loader.exec_module(sublist)
Sublist, Second = sublist.Sublist, sublist.Second


class Node:
    pass


class Python(Second):
    def __del__(self):
        dels.append(1)


def cycle(tp):
    n = Node()
    v = tp([n, "a", 5, (n,)])
    n.v = v
    v.append(v)
    return v, weakref.ref(n)


print("cycles through the fields of C")
for tp in Sublist, Second, Python:
    refs, dels, before = [], [], sublist.count_ends()
    print(tp.__mro__, tp.__doc__, tp.__text_signature__)
    for i in range(1000):
        v, ref = cycle(tp)
        refs.append(ref)
        if i % 100 == 0:
            gc.collect()
    print(v[1:3], v.extra[0] is v, len(v.extra[1]), repr(tp([1])))
    gc.collect()
    print(sum(ref() is not None for ref in refs), refs[-1]().v is v)
    del v
    gc.collect()
    print(sum(ref() is not None for ref in refs), len(dels),
          sublist.count_ends() - before)

print("objects that only C has seen")
v = Sublist("ab")
[extra] = [x for x in gc.get_referents(v) if type(x) is tuple]
print(extra[0] is v, extra[1], any(x is extra for x in gc.get_referrers(v)))
v.__init__("cd")
print(v, v == ["c", "d"], v + [1], extra[1])

print("a collection while C fills a tuple")
n = Node()
n.ref, items = weakref.ref(n), [n]
sublist.begin(5)
gc.collect()
print(any(x is items for x in gc.get_objects()))
done = sublist.finish(items)
items.append(done)
print(done[0], done[1] is items)
ref = n.ref
del n, items, done
gc.collect()
print(ref())
