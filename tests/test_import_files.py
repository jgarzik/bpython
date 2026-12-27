# Modules, packages and namespace packages found on sys.path, relative
# imports, from-lists, import *, and the errors of each.
import sys

root = sys.path[0]
print(root.endswith("tests"), __file__ == root + "/test_import_files.py")
print(__name__, __spec__, __cached__, __package__)


def tail(path):
    return path[len(root):] if path.startswith(root) else path


import myhelper
print(myhelper.add(2, 3), myhelper.GREETING, myhelper.__name__)
print(tail(myhelper.__file__),
      tail(myhelper.__cached__).replace(sys.implementation.cache_tag, "TAG"))
print(repr(myhelper.__package__), hasattr(myhelper, "__path__"))
print(sys.modules["myhelper"] is myhelper, myhelper.__spec__.name)
print(tail(myhelper.__spec__.origin), myhelper.__spec__.parent == "")
print(myhelper.__spec__.has_location, myhelper.__spec__.cached ==
      myhelper.__cached__, myhelper.__spec__.submodule_search_locations)
print(repr(myhelper).replace(root, ""))
print(myhelper.__builtins__ is __builtins__.__dict__)
import myhelper as again
print(again is myhelper)

from myhelper import add, double as twice
print(add(1, 1), twice(4))
try:
    from myhelper import missing
except ImportError as e:
    print(type(e).__name__, str(e).replace(root, ""), e.name,
          tail(e.path), e.name_from)

import relpkg
print(relpkg.__package__, [tail(p) for p in relpkg.__path__])
print(tail(relpkg.__file__), relpkg.__spec__.parent,
      [tail(p) for p in relpkg.__spec__.submodule_search_locations])
print(relpkg.sub.deep.D, relpkg.sub.deep.__package__,
      relpkg.sub.deep.__spec__.parent, relpkg.mod.__package__)
print(sorted(n for n in sys.modules if n.startswith("relpkg")))

import imppkg.aa.dd
print(imppkg.aa.dd.NAME, imppkg.aa.NAME, imppkg.__name__)
import imppkg.aa.bb.cc as cc
print(cc.__name__, cc.__package__)
from imppkg.aa import bb
print(bb.__name__, bb is sys.modules["imppkg.aa.bb"])
from imppkg import aa as pkg_aa
print(pkg_aa.NAME)
print(imppkg.__file__, imppkg.__spec__.origin, imppkg.__spec__.has_location)
print(repr(imppkg).replace(root, ""), type(imppkg.__path__).__name__ != "")

m = __import__("imppkg.aa.dd")
print(m.__name__)
m = __import__("imppkg.aa.dd", fromlist=["NAME"])
print(m.__name__)
m = __import__("imppkg.aa", globals(), locals(), ["dd", "nothing"], 0)
print(m.__name__)

for bad in ("no_such_module_xyz", "myhelper.sub", "imppkg.zz", "imppkg.aa.zz.q"):
    try:
        __import__(bad)
    except ModuleNotFoundError as e:
        print(type(e).__name__, e, e.name, e.path)

for call in (lambda: __import__(""), lambda: __import__(5),
             lambda: __import__("x", level=-1),
             lambda: __import__("x", {}, {}, [], 1),
             lambda: __import__("x", {"__name__": "top"}, {}, [], 1),
             lambda: __import__("x", {"__package__": "relpkg"}, {}, [], 3),
             lambda: __import__("x", {"__package__": 5}, {}, [], 1),
             lambda: __import__("x", [], {}, [], 1),
             lambda: __import__("imppkg.aa", fromlist=[5])):
    try:
        call()
    except Exception as e:
        print(type(e).__name__, e)

print(__import__("mod", {"__package__": "relpkg"}, {}, ["VALUE"], 1).VALUE)
print(__import__("mod", {"__package__": "relpkg.sub"}, {}, ["x"], 2).__name__)
print(__import__("sub.deep", {"__package__": "relpkg"}, {}, [], 1).__name__)
print(__import__("", {"__package__": "relpkg.sub"}, {}, [], 1).__name__)
print(__import__("", {"__name__": "relpkg", "__path__": []}, {}, [], 1).__name__)
print(__import__("", {"__name__": "relpkg.mod"}, {}, [], 1).__name__)

sys.modules["blocked_mod"] = None
try:
    import blocked_mod
except ImportError as e:
    print(type(e).__name__, e, e.name)
del sys.modules["blocked_mod"]

try:
    import importfail.raises_value
except ValueError as e:
    print("ValueError", e, "importfail.raises_value" in sys.modules,
          "importfail" in sys.modules)

try:
    import circ_partner_a
except ImportError as e:
    print(str(e).replace(root, ""), e.name)
print("circ_partner_a" in sys.modules, "circ_partner_b" in sys.modules)

from starmod import *
print(A, B, "_hidden" in globals())
from importstar_mods.all_ok import *
print(shown, "hidden" in globals())
try:
    from importstar_mods.all_int import *
except TypeError as e:
    print("all_int", e)
try:
    from importstar_mods.all_missing import *
except AttributeError as e:
    print("all_missing", e)
from importstar_mods.all_tuple import *
from importstar_mods.all_str import *
from importstar_mods.all_pkg import *
print(sorted(n for n in globals() if len(n) == 1 or n in ("leaf", "here")), here)

sys.path.insert(0, root + "/nspkg_a")
sys.path.insert(1, root + "/nspkg_b")
import alpha
print(alpha.__file__, [tail(p) for p in alpha.__path__], alpha.__package__)
print(alpha.__spec__.origin, alpha.__spec__.has_location,
      hasattr(alpha, "__cached__"))
print(repr(alpha).replace(root, ""))
import alpha.one, alpha.two, alpha.deep.three
print(sorted(n for n in sys.modules if n.startswith("alpha")))
import regular.inside
print(tail(regular.__file__), regular.inside.__name__)
import shadowed
print(tail(shadowed.__file__))
try:
    import shadowed.ghost
except ImportError as e:
    print(type(e).__name__, e)

saved = sys.path[:]
sys.path[:] = [5, None, root]
import pep562helper
print(pep562helper.__name__)
sys.path[:] = saved
