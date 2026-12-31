# Code that reads a dict or a set whole while another thread writes to it.
# Each item that is read must stay alive until the reader is done with it.
import collections
import copy
import functools
import json
import marshal
import operator
import pickle
import threading
import time
import types
import xml.etree.ElementTree as ET


def keywords(**kwargs):
    return kwargs


BASE = {f"n{i}": str(i) for i in range(6)}
OTHER = dict.fromkeys(BASE, "x")

DICT_READERS = {
    "dict": dict,
    "star": lambda d: {**d},
    "update": lambda d: {"z": 1}.update(d),
    "or": lambda d: d | OTHER,
    "copy": lambda d: d.copy(),
    "repr": repr,
    "eq": lambda d: d == OTHER,
    "list": lambda d: list(d.items()),
    "keys": lambda d: [k for k in d],
    "values": lambda d: [v for v in d.values()],
    "items": lambda d: [i for i in d.items()],
    "reversed": lambda d: [i for i in reversed(d.items())],
    "frozenset": lambda d: frozenset(d.items()),
    "and": lambda d: d.items() & OTHER.items(),
    "xor": lambda d: d.items() ^ OTHER.items(),
    "fromkeys": dict.fromkeys,
    "json": json.dumps,
    "pickle": pickle.dumps,
    "marshal": marshal.dumps,
    "deepcopy": copy.deepcopy,
    "call": lambda d: keywords(**d),
    "partial": lambda d: functools.partial(keywords, **d)(a=1),
    "methodcaller": lambda d: operator.methodcaller("format", **d)(""),
    "join": lambda d: "".join(d.values()),
    "defaultdict": lambda d: collections.defaultdict(int, d),
    "namespace": lambda d: repr(types.SimpleNamespace(**d)),
    "proxy": lambda d: repr(types.MappingProxyType(d)),
    "element": lambda d: ET.Element("x", d, a="b").items(),
}

SET_READERS = {
    "set": set,
    "iter": lambda s: [k for k in s],
    "repr": repr,
    "or": lambda s: s | {"z"},
    "xor": lambda s: s ^ {"z"},
    "fromkeys": dict.fromkeys,
    "marshal": marshal.dumps,
    "pickle": pickle.dumps,
}


def write_dict(d, i):
    for key in BASE:
        d[key] = str(i)
    d.pop("n3", None)
    d[f"e{i % 40}"] = str(i)
    if i % 25 == 0:
        d.clear()
        d.update(BASE)


def write_set(s, i):
    s.add(f"e{i}")
    s.discard(f"e{i - 5}")
    if i % 25 == 0:
        s.clear()


def race(target, write, readers, seconds=0.04):
    stop = threading.Event()

    def writer():
        i = 0
        while not stop.is_set():
            i += 1
            write(target, i)

    def reader(read):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            try:
                read(target)
            except RuntimeError:
                pass        # changed size during iteration

    writing = threading.Thread(target=writer)
    writing.start()
    for read in readers.values():
        reading = [
            threading.Thread(target=reader, args=(read,)) for _ in range(2)
        ]
        for thread in reading:
            thread.start()
        for thread in reading:
            thread.join()
    stop.set()
    writing.join()


race(dict(BASE), write_dict, DICT_READERS)
print("dict readers ok")
race(set(BASE), write_set, SET_READERS)
print("set readers ok")


# The two threads take the same two sets in opposite order.
def merge(a, b):
    for _ in range(5000):
        a |= b
        a.clear()


left, right = set(), set()
threads = [
    threading.Thread(target=merge, args=pair)
    for pair in ((left, right), (right, left))
]
for thread in threads:
    thread.start()
for thread in threads:
    thread.join()
print("merges ok")


# One iterator that several threads use up.
def drain(iterator):
    try:
        for _ in iterator:
            pass
    except RuntimeError:
        pass


for _ in range(200):
    for shared in (iter(dict(BASE).items()), iter(set(BASE))):
        threads = [
            threading.Thread(target=drain, args=(shared,)) for _ in range(3)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
print("shared iterators ok")
