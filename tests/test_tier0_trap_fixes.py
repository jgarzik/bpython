"""Regression tests for the 4 Tier-0 blood-trap runtime crashes:
1. _warnings.warn() with heap Warning subclass whose __str__ raises (decref underflow)
2. Calling function with len(__defaults__) > co_argcount (bind_defaults u64 underflow)
3. posix.sched_param(sched_priority=...) keyword arg (args.kw treated as dict)
4. Inlined comprehension cell variable shadowing outer global (OOB OP_LOAD_CLOSURE)
"""

import os
import warnings


# 1. Warnings instance with bad __str__ (borrowed heap Warning subclass decref)
class BadStrWarning(Warning):
    def __str__(self):
        return "%(err)" % {"err": "no conversion char"}


try:
    warnings.warn(BadStrWarning())
    assert False, "expected ValueError"
except ValueError:
    pass
print("warnings_bad_str ok")


# 2. Function with more __defaults__ than co_argcount
def f_defs(a, b=10):
    return (a, b)


f_defs.__defaults__ = (1, 2, 3, 4)
assert f_defs() == (3, 4)
assert f_defs(99) == (99, 4)
assert f_defs(7, 8) == (7, 8)
print("too_many_defaults ok")


# 3. posix.sched_param with keyword argument
if hasattr(os, "sched_param"):
    p = os.sched_param(sched_priority=0)
    assert p.sched_priority == 0
    try:
        os.sched_param(0, sched_priority=1)
        assert False, "expected TypeError"
    except TypeError:
        pass
    try:
        os.sched_param(bogus=1)
        assert False, "expected TypeError"
    except TypeError:
        pass
print("sched_param_kw ok")


# 4. Inlined comprehension cell shadowing outer global in function scope
def _run_comp_global_cell():
    ns = {}
    exec(
        "def f():\n"
        "    return [lambda: x for x in (x, [1, 2])[1]]\n"
        "x = ...\n"
        "y = [fn() for fn in f()]\n",
        ns,
    )
    assert ns["y"] == [2, 2], ns["y"]


_run_comp_global_cell()
print("comp_cell_shadows_global ok")
