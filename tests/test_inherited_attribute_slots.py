"""Static types inherit generic attribute wrappers after gh-117482."""

import contextvars
import sys
import types


def check_inherited(cls, method):
    if sys.implementation.name == "cpython" and sys.version_info < (3, 12, 5):
        return
    if method in vars(cls) or getattr(cls, method) is not getattr(object, method):
        raise AssertionError((cls, method))


ctx = contextvars.Context()
for cls in (
    types.AsyncGeneratorType,
    types.BuiltinFunctionType,
    types.CellType,
    types.ClassMethodDescriptorType,
    types.CodeType,
    types.CoroutineType,
    types.FrameType,
    types.GeneratorType,
    types.GetSetDescriptorType,
    types.MappingProxyType,
    types.MemberDescriptorType,
    types.MethodDescriptorType,
    types.MethodWrapperType,
    types.SimpleNamespace,
    types.TracebackType,
    types.WrapperDescriptorType,
    type(ctx.keys()),
    type(ctx.values()),
    type(ctx.items()),
):
    check_inherited(cls, "__getattribute__")

for cls in (
    BaseException,
    types.FrameType,
    types.MethodType,
    types.ModuleType,
    types.SimpleNamespace,
):
    check_inherited(cls, "__setattr__")
    check_inherited(cls, "__delattr__")

ns = types.SimpleNamespace()
ns.a = 4
print(ns.a)
del ns.a
print(vars(ns))
