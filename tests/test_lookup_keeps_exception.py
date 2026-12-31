"""A lookup that may find nothing must not hide other exceptions."""
import builtins
import pickle


class KeyErrorChild(KeyError):
    pass


def define_class(error):
    class Builtins(dict):
        def __getitem__(self, key):
            if key == "__build_class__":
                raise error
            return dict.__getitem__(self, key)

    namespace = {"__builtins__": Builtins(vars(builtins)), "__name__": "m"}
    try:
        exec("class X: pass", namespace)
    except Exception as exc:
        print(type(exc).__name__, exc, repr(exc.__context__))


for error in (
    ZeroDivisionError("lookup"),
    LookupError("lookup"),
    KeyError("lookup"),
    KeyErrorChild("lookup"),
):
    print("-- __build_class__:", type(error).__name__)
    define_class(error)


class Meta(type):
    error = None

    def __getattr__(cls, name):
        if name == "__getinitargs__" and Meta.error is not None:
            raise Meta.error
        raise AttributeError(name)


class Loaded(metaclass=Meta):
    pass


INST = b"(i__main__\nLoaded\n."
OBJ = b"(c__main__\nLoaded\no."

for error in (None, AttributeError("lookup"), ZeroDivisionError("lookup")):
    Meta.error = error
    for data in (INST, OBJ):
        print("-- __getinitargs__:", type(error).__name__)
        try:
            print(type(pickle.loads(data)).__name__)
        except Exception as exc:
            print(type(exc).__name__, exc)
