"""Reattach a detached ctypes call across nested C API calls."""

import ctypes
import os
import subprocess
import tempfile


probe = b"""
int probe(int (*ensure)(void), void (*release)(int), void *(*error)(void)) {
    int outer = ensure();
    int inner = ensure();
    int pending = error() != 0;
    release(inner);
    pending |= error() != 0;
    release(outer);
    return 100 * outer + 10 * inner + pending;
}
"""

api = ctypes.pythonapi
with tempfile.TemporaryDirectory() as directory:
    path = os.path.join(directory, "probe.so")
    subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC",
                    "-x", "c", "-", "-o", path], input=probe, check=True)
    for loader in (ctypes.CDLL, ctypes.PyDLL):
        f = loader(path).probe
        f.argtypes = (ctypes.c_void_p,) * 3
        print(f(api.PyGILState_Ensure, api.PyGILState_Release,
                api.PyErr_Occurred))
