# Cycle collector (PEP 442) and the gc module.
import gc
import _weakref

# Drain any startup cycles before testing.
gc.collect()
gc.collect()

# Enable / disable / thresholds / debug constants.
print(gc.isenabled(), gc.get_threshold())
print(gc.DEBUG_STATS, gc.DEBUG_COLLECTABLE, gc.DEBUG_UNCOLLECTABLE,
      gc.DEBUG_SAVEALL, gc.DEBUG_LEAK)
gc.disable()
print(gc.isenabled())
gc.enable()
print(gc.isenabled())

old_thresh = gc.get_threshold()
gc.set_threshold(500, 8, 4)
print(gc.get_threshold())
gc.set_threshold(600)
print(gc.get_threshold())
gc.set_threshold(*old_thresh)

# Basic list/dict/instance cycle collection verified via weakref.
class Node:
    pass


n1 = Node()
n2 = Node()
n1.other = n2
n2.other = n1
w1 = _weakref.ref(n1)
w2 = _weakref.ref(n2)
del n1, n2
print("before collect:", w1() is not None, w2() is not None)
n_found = gc.collect()
print("after collect:", n_found > 0, w1(), w2())

# Reachable weakref callback fires; cycle-internal weakref callback does not.
log = []
a = Node()
a.self = a
ext_ref = _weakref.ref(a, lambda r: log.append("external"))
a.inner = _weakref.ref(a, lambda r: log.append("internal"))
del a
gc.collect()
print("weakref callbacks:", log, ext_ref())

# PEP 442: __del__ on a cycle runs once, cycle is still collected.
del_log = []


class Final:
    def __init__(self, tag):
        self.tag = tag

    def __del__(self):
        del_log.append(self.tag)


f1 = Final("f1")
f2 = Final("f2")
f1.peer = f2
f2.peer = f1
wf1 = _weakref.ref(f1)
wf2 = _weakref.ref(f2)
del f1, f2
gc.collect()
print("finalized:", sorted(del_log), wf1(), wf2(), len(gc.garbage))

# Resurrection: a __del__ that saves self keeps the cycle alive, and
# is_finalized() reports True while __del__ is not called a second time.
saved = []


class Zombie:
    def __del__(self):
        saved.append(self)


z = Zombie()
z.loop = z
wz = _weakref.ref(z)
del z
gc.collect()
print("resurrected:", len(saved), gc.is_finalized(saved[0]), wz())
saved[0].loop = None
saved.clear()
gc.collect()
print("after release:", len(saved))

# Generator cycle is finalized (finally block runs) and collected.
gen_log = []


def gen_cycle():
    holder = []
    try:
        g_ref = yield holder
        holder.append(g_ref)
        yield
    finally:
        gen_log.append("closed")


g = gen_cycle()
h = next(g)
g.send(g)
wg = _weakref.ref(g)
del g, h
gc.collect()
print("gen cycle:", gen_log, wg())

# Bound method cycle.
class MethodHolder:
    def f(self):
        pass


mh = MethodHolder()
mh.bound = mh.f
wmh = _weakref.ref(mh)
del mh
gc.collect()
print("method cycle:", wmh())

# Introspection: is_tracked, get_referents, get_referrers, get_objects.
print("tracked:", gc.is_tracked(1), gc.is_tracked("abc"), gc.is_tracked([]),
      gc.is_tracked({1: []}))
sentinel = Node()
box = [sentinel]
print("in referents:", sentinel in gc.get_referents(box))
print("in referrers:", box in gc.get_referrers(sentinel))
print("in objects:", box in gc.get_objects())

# Callbacks fire with start and stop phases.
cb_log = []


def on_gc(phase, info):
    cb_log.append((phase, info["generation"],
                   "collected" in info, "uncollectable" in info))


gc.callbacks.append(on_gc)
gc.collect(1)
gc.callbacks.remove(on_gc)
print("callbacks:", cb_log)

# DEBUG_SAVEALL saves cyclic garbage in gc.garbage instead of clearing.
gc.set_debug(gc.DEBUG_SAVEALL)
print("debug:", gc.get_debug())
s = Node()
s.loop = s
del s
gc.collect()
print("saved garbage:", len(gc.garbage) > 0)
gc.set_debug(0)
for item in gc.garbage:
    if isinstance(item, Node):
        item.loop = None
gc.garbage.clear()
gc.collect()
print("cleared garbage:", len(gc.garbage))

# Argument error checking.
for call in (
    lambda: gc.collect(3),
    lambda: gc.collect(-1),
    lambda: gc.get_objects(3),
    lambda: gc.get_objects(-2),
    lambda: gc.set_threshold(),
    lambda: gc.set_threshold(1, 2, 3, 4),
):
    try:
        call()
    except (ValueError, TypeError) as e:
        print(type(e).__name__, e)
