"""Bytecode exposed by exception and multiline super monitoring."""

import dis


def caught():
    try:
        _line = 2
        raise KeyError
    except:  # noqa: E722 - exercise the bare handler layout
        _line = 5
    _line = 6


def cleanup():
    try:
        pass
    finally:
        print(1)


def branch(flag):
    if flag:
        value = 2
    return value


def definite(flag):
    if flag:
        value = 2
    else:
        value = 3
    return value


class Child:
    def method(self, x):
        # fmt: off
        return super(
        ).method(
            x
        )
        # fmt: on


for function in (caught, cleanup, branch, definite, Child.method):
    print(function.__name__)
    for op in dis.get_instructions(function):
        print(op.offset, op.opname, op.positions.lineno)
