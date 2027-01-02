"""Native read-only members expose the member descriptor protocol."""

import types


async def coro():
    pass


async def agen():
    yield 1


c = coro()
c.close()
for obj, name in (
    (c, "cr_origin"),
    (agen(), "ag_running"),
    ((1).__add__, "__self__"),
    (str | int, "__args__"),
):
    cls = type(obj)
    member = vars(cls)[name]
    print(name, type(member) is types.MemberDescriptorType)
    print(member.__objclass__ is cls, member.__get__(obj, cls))
    for args in ((obj, name, None), (obj, name)):
        try:
            if len(args) == 3:
                setattr(*args)
            else:
                delattr(*args)
        except AttributeError as exc:
            print(str(exc))
