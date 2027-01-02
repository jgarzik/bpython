"""Check local initialization across blocks and comprehension restores."""

import dis


def show_loads(func, minimum):
    for ins in dis.get_instructions(func):
        if ins.opname.startswith("LOAD_FAST") and ins.arg >= minimum:
            print(ins.opname, ins.argval)


args = ", ".join(f"a{i}" for i in range(65))
namespace = {}
exec(
    f"""def wide({args}):
    x = a64
    y = a64
    if a0:
        x = y
    z = x + x
    del x
    return x + x
""",
    namespace,
)
show_loads(namespace["wide"], 64)


def restored(seq):
    x = 3
    a = [x + x for x in seq]
    return a, x + x


def missing(seq):
    if not seq:
        x = 1
    return [x for x in seq], x + x


for func in (restored, missing):
    show_loads(func, 0)
    for seq in ([], [2]):
        try:
            print(func(seq))
        except UnboundLocalError:
            print("unbound")
