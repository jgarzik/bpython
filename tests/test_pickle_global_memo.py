"""STACK_GLOBAL module identity and legacy keyword constructors."""
import copyreg
import pickle
import pickletools


class Item:
    def __new__(cls, x, *, tag):
        obj = super().__new__(cls)
        obj.x, obj.tag = x, tag
        return obj

    def __getnewargs_ex__(self):
        return (self.x,), dict(tag=self.tag)


for proto in (2, 3, 4, 5):
    data = pickle.dumps(Item(12, tag="hello"), proto)
    obj = pickle.loads(data)
    print(proto, b"partial" in data, obj.x, obj.tag,
          [op.name for op, _, _ in pickletools.genops(data)
           if op.name in ("REDUCE", "NEWOBJ_EX")])

for proto in (4, 5):
    print(pickle.dumps([int, str, ..., type(NotImplemented)], proto))


def identity(value):
    return value


for proto in (4, 5):
    for value in (Item, identity):
        print(pickle.dumps([value.__qualname__, value], proto))

for code in (1, 256, 65536):
    copyreg.add_extension(__name__, "Item", code)
    try:
        for proto in (2, 3, 4, 5):
            print(pickle.dumps([Item, Item], proto))
    finally:
        copyreg.remove_extension(__name__, "Item", code)
