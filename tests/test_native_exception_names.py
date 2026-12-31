"""Exceptions of native modules: their repr has no module, unlike a traceback."""
import importlib
import traceback

NAMES = """zlib.error struct.error binascii.Error binascii.Incomplete _csv.Error
    pyexpat.error _socket.gaierror _socket.herror _lzma.LZMAError
    _sqlite3.Error _sqlite3.OperationalError _ssl.SSLError
    decimal.InvalidOperation _queue.Empty _pickle.PicklingError
    _pickle.UnpicklingError""".split()

for full_name in NAMES:
    module, name = full_name.rsplit(".", 1)
    cls = getattr(importlib.import_module(module), name)
    print(cls, cls.__module__, cls.__qualname__)
    print(repr(cls("text")), repr(cls()), repr(cls(1, "two")))
    print(traceback.format_exception_only(cls("text")))


class Derived(importlib.import_module("zlib").error):
    pass


print(repr(Derived("text")))
