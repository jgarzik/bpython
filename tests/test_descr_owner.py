"""A descriptor keeps the class that it belongs to alive."""
import gc
import weakref


def make():
    class Owner:
        __slots__ = "x", "__dict__", "__weakref__"

    space = Owner.__dict__
    return [space[n] for n in Owner.__slots__], weakref.ref(Owner), Owner()


def reuse_memory():
    """Makes classes where a freed one may have been."""
    return [type(f"Other{i}", (), {"__slots__": ("a", "b")})
            for i in range(200)]


descriptors, alive, thing = make()
thing.x = 5
gc.collect()
others = reuse_memory()
for d in descriptors:
    print(d, d.__objclass__, d.__qualname__)
print(descriptors[0].__get__(thing), alive() is type(thing))

print("without an instance")
del thing, d
gc.collect()
print(alive() is not None, descriptors[0].__objclass__)
try:
    descriptors[0].__get__(others[0]())
except TypeError as e:
    print(e)

print("collected")
del descriptors
gc.collect()
print(alive())

# The class and its descriptors refer to each other.
alive = [make()[1] for _ in range(20)]
gc.collect()
print([r() for r in alive] == [None] * 20)
