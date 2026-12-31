"""Command line options as `sys.flags` and the C variables show them."""
import os
import subprocess
import sys

CODE = """
import sys
from ctypes import c_int, pythonapi
print(tuple(sys.flags)[:13])
names = ["Py_UTF8Mode", "Py_NoUserSiteDirectory"]
names += [f"Py_{name}Flag" for name in (
    "Debug", "Verbose", "Quiet", "Interactive", "Inspect", "Optimize",
    "NoSite", "BytesWarning", "Frozen", "IgnoreEnvironment",
    "DontWriteBytecode", "UnbufferedStdio", "HashRandomization",
    "Isolated")]
print([c_int.in_dll(pythonapi, name).value for name in names])
"""

for options in ([], ["-i"], ["-d"], ["-v"], ["-vv"], ["-q"], ["-O"], ["-OO"],
                ["-S"], ["-b"], ["-bb"], ["-E"], ["-B"], ["-s"], ["-u"],
                ["-I"], ["-X", "utf8"]):
    done = subprocess.run([sys.executable, *options, "-c", CODE],
                          stdin=subprocess.DEVNULL, capture_output=True,
                          text=True)
    print(*options, done.returncode, done.stdout)

for name in ("INSPECT", "UNBUFFERED", "OPTIMIZE", "VERBOSE",
             "DONTWRITEBYTECODE", "NOUSERSITE", "UTF8"):
    done = subprocess.run([sys.executable, "-c", CODE],
                          stdin=subprocess.DEVNULL, capture_output=True,
                          text=True, env={**os.environ, f"PYTHON{name}": "1"})
    print(name, done.returncode, done.stdout)
