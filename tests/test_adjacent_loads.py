# Fused loads must preserve exception sites and reference ownership.
import sys


def at(seq, key):
    return seq[key]


def first(seq):
    return seq[0]


def add(a, b):
    return a + b


class Offset(list):
    def __getitem__(self, index):
        return index + 5


value = object()
seq = [value]
for _ in range(100):
    assert at(seq, 0) is value
    assert first(seq) is value
    assert add(1, 2) == 3
print(at(seq, -1) is value, at(Offset(), 3), first(Offset()))
print(add(2**62, 2**62), add("a", "b"), add([2], [3]))
try:
    at(seq, 4)
except IndexError as exc:
    print(exc, exc.__traceback__.tb_next.tb_lineno)


monitor = sys.monitoring
event = monitor.events.INSTRUCTION
monitor.use_tool_id(4, "adjacent")
monitor.register_callback(4, event, lambda code, offset: print(offset))
monitor.set_local_events(4, at.__code__, event)
at(seq, 0)
monitor.set_local_events(4, at.__code__, 0)
monitor.register_callback(4, event, None)
monitor.free_tool_id(4)
