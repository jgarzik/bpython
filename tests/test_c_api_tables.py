"""An absent native number table is inherited from the primary base."""
import ctypes as c
from pathlib import Path
import subprocess
import tempfile

with tempfile.TemporaryDirectory() as tmp:
    lib = str(Path(tmp) / "tables.so")
    src = Path(__file__).parent / "capi" / "tables.c"
    subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC",
                    "-o", lib, str(src)], check=True)
    dll = c.PyDLL(lib)
    dll.make_text.restype = c.py_object
    Text = dll.make_text()
    print(Text("abc") * 2)
