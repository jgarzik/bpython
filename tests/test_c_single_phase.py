"""Extension modules whose init function makes the module itself."""
import _imp
import glob
import importlib.machinery
import importlib.util
import subprocess
import sys
import _xxsubinterpreters
from types import SimpleNamespace

LIB = "/usr/lib/python3.12/lib-dynload"
[PATH] = glob.glob(f"{LIB}/_testsinglephase.*.so")
NAME = "_testsinglephase"


def create(name, path=PATH):
    return _imp.create_dynamic(SimpleNamespace(name=name, origin=path))


def load(name):
    loader = importlib.machinery.ExtensionFileLoader(name, PATH)
    spec = importlib.util.spec_from_file_location(name, PATH, loader=loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def attempt(f, *args):
    try:
        print("  ->", ascii(f(*args)).replace(PATH, "PATH"))
    except Exception as e:
        print("  ", type(e).__name__, ascii(str(e)).replace(PATH, "PATH"))


if sys.argv[1:] == ["again"]:
    # A child process for the message of the option -v.
    create(NAME)
    create(NAME)
    sys.exit()

print("import")
# A separate reference installation may contain another copy. The
# ordinary import and create_dynamic must use the same shared object.
sys.path.insert(0, LIB)
try:
    import _testsinglephase as first
finally:
    sys.path.pop(0)
print(first is sys.modules[NAME], first.__file__ == PATH, first.__doc__)
print(first.__spec__.origin == PATH, type(first.__loader__).__name__)
print(list(vars(first)))
print(first.int_const, first.str_const, type(first._module_initialized))
print(first.state_initialized() == first._module_initialized > 0)
print(first.sum(3, -5), first.initialized_count())
print(first.look_up_self() is first)
attempt(first.sum, 1)
attempt(first.sum, 1, "2")
attempt(first.sum, -2**63, 2**63 - 1)
attempt(first.sum, 2**63, 1)

print("exception")
error = first.error
print(error, error.__mro__, error.__module__, error.__qualname__)
print(sorted(vars(error)))
try:
    raise error("text", 1)
except first.error as e:
    print(repr(e))

print("load again")
first.extra = 1
first.int_const = 5
again = load(NAME)
print(again is first, first.int_const, first.extra)
del sys.modules[NAME]
fresh = load(NAME)
print(fresh is first, fresh.int_const, hasattr(fresh, "extra"))
print(fresh.sum is first.sum, fresh.error is error)
print(fresh.initialized_count(), fresh.look_up_self() is fresh)
print(fresh.state_initialized() == first.state_initialized())
print(list(vars(fresh)))

print("other names")
for name in f"{NAME}_basic_wrapper", f"{NAME}_basic_copy", f"pkg.{NAME}":
    m = create(name)
    print(name, m.__name__, m.sum.__module__, m.__spec__, m.__package__)
    print("  ", sys.modules[name] is m, m.__file__ == PATH)
    print("  ", m.initialized_count(), m.look_up_self() is m,
          first.look_up_self() is m)
    print("  ", create(name) is m, m.initialized_count())

print("modules that can start again")
for name in f"{NAME}_with_reinit", f"{NAME}_with_state":
    m1 = create(name)
    m2 = create(name)
    print(name, m1 is m2, sys.modules[name] is m2)
    print("  ", hasattr(m1, "__file__"), hasattr(m2, "__file__"))
    print("  ", m1.look_up_self() is m1, m2.look_up_self() is m2)
    print("  ", m1.error is m2.error, m1.sum is m2.sum)
print(m1.state_initialized() != m2.state_initialized())
print(m1._clear_module_state(), m1.state_initialized(),
      m2.state_initialized() > 0)
m = create(f"q.{NAME}_with_state")
print(m.__name__, create(f"q.{NAME}_with_state").__name__)
del m, m1, m2

print("exec")
for m in fresh, load(f"{NAME}_with_reinit"), load(f"{NAME}_with_state"), sys:
    print([_imp.exec_dynamic(m) for _ in range(3)])
print(_imp.exec_dynamic(3))

print("what is in sys.modules")
sys.modules[NAME] = 7
m = create(NAME)
print(type(m).__name__, sys.modules[NAME] is m)

print("errors")
attempt(create, "x", None)
attempt(create, "x", b"/a")
attempt(create, 1)
attempt(create, None)
attempt(create, "a\ud800")
attempt(create, "x", "/a\ud800")
attempt(create, NAME + "_none")
attempt(create, NAME + "_n\xe4me")

print("in an interpreter that refuses such modules")
interp = _xxsubinterpreters.create(isolated=False)
for name in f"{NAME}_basic_copy", f"{NAME}_with_state":
    try:
        _xxsubinterpreters.run_string(interp, f"""if True:
            import _imp
            from types import SimpleNamespace
            _imp._override_multi_interp_extensions_check(1)
            _imp.create_dynamic(
                SimpleNamespace(name={name!r}, origin={PATH!r}))
        """)
    except _xxsubinterpreters.RunFailedError as e:
        print("  ", e)
_xxsubinterpreters.destroy(interp)

print("message")
out = subprocess.run([sys.executable, "-v", __file__, "again"],
                     capture_output=True, text=True)
for line in out.stderr.splitlines():
    if "previously loaded" in line:
        print(line.replace(PATH, "PATH"))
