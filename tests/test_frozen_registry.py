"""All enabled names resolve to the same code through both _imp APIs."""
import _imp
import marshal

for name in _imp._frozen_module_names():
    data, package, origin = _imp.find_frozen(name, withdata=True)
    code = _imp.get_frozen_object(name)
    assert _imp.is_frozen_package(name) == package
    assert marshal.loads(data).co_filename == code.co_filename
    print(name, package, origin, code.co_filename)

_imp._override_frozen_modules_for_tests(-1)
try:
    print(_imp._frozen_module_names())
finally:
    _imp._override_frozen_modules_for_tests(0)

for name in ("__hello_only__", "__hello_alias__", "__phello__.__init__"):
    module = _imp.init_frozen(name)
    assert module.__origname__ == _imp.find_frozen(name)[2]
