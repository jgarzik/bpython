# The capsules by which C extensions find each other's functions.
import _curses
import _datetime
import _socket
import pyexpat
import unicodedata

for module, name in ((_curses, "_C_API"), (_datetime, "datetime_CAPI"),
        (_socket, "CAPI"), (pyexpat, "expat_CAPI"),
        (unicodedata, "_ucnhash_CAPI")):
    capsule = getattr(module, name)
    print(repr(capsule).split(" at 0x")[0], type(capsule))

try:
    type(capsule)()
except TypeError as e:
    print(e)
