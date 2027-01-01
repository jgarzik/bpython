"""Compare branch opcodes and the truth tests performed by those branches."""

import dis


def branch(condition):
    namespace = {}
    exec(f"def f(x, y):\n if {condition}: return 1\n return 2", namespace)
    return namespace["f"]


for condition in (
    "not x",
    "not not x",
    "x is None",
    "x is not None",
    "not (x is None)",
    "not (x is not None)",
    "None is x",
    "x is y",
    "not (x is y)",
    "not not (x is y)",
    "not (x in (y,))",
    "not x and (y is None or x)",
    "not (x or y is not None)",
    "x is not None and not y",
):
    f = branch(condition)
    code = list(dis.get_instructions(f))
    print(condition, [i.opname for i in code])
    print([(i.argval, i.positions.col_offset, i.positions.end_col_offset)
           for i in code if i.opname.startswith("POP_JUMP")])
    print([f(x, y) for x in (None, 0, 1) for y in (None, 0, 1)])


def contexts(x):
    assert x is not None
    while not x:
        return None
    match x:
        case _ if x is None:
            return 0
    return 1 if not x else 2


print([i.opname for i in dis.get_instructions(contexts)
       if i.opname.startswith("POP_JUMP")])


class Probe:
    def __bool__(self):
        print("checked")
        return False


# A short-circuited operand must not be converted to bool twice.
print(branch("x and not y")(Probe(), Probe()))
print(branch("x is None")(Probe(), None))


def values(x):
    return not x, x is None, x is not None


print([i.opname for i in dis.get_instructions(values)])
