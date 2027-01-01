"""Nested callbacks after tightening the process address space limit."""
import ctypes as c
import os
import resource
import sys

@c.PYFUNCTYPE(c.c_int, c.c_int)
def recurse(depth):
    return recurse(depth - 1) + 1 if depth else 0

if sys.platform == "linux":
    pid = os.fork()
    if pid == 0:
        with open("/proc/self/statm") as status:
            pages = int(status.read().split()[0])
        limit = pages * os.sysconf("SC_PAGE_SIZE") + (6 << 20)
        resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
        os._exit(int(recurse(3) != 3))
    print(os.waitpid(pid, 0)[1])
