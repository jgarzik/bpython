"""Failed imports show no frames of importlib, unless a loader is at fault."""
import importlib
import importlib.machinery
import os
import subprocess
import sys
import tempfile
import traceback

FILES = {
    "raises_import_error": "raise ImportError('inside')\n",
    "raises_value_error": "def deep():\n    raise ValueError('inside')\ndeep()\n",
    "imports_missing": "import not_there\n",
    "imports_failing": "import raises_value_error\n",
    "from_missing": "from os import not_there\n",
    "bad_syntax": "x = = 1\n",
    "package/__init__": "",
    "package/child": "1 / 0\n",
    "failing/__init__": "1 / 0\n",
    "failing/child": "",
}


class Loader:
    def __init__(self, error):
        self.error = error

    def create_module(self, spec):
        raise self.error

    def exec_module(self, module):
        pass


class Finder:
    ERRORS = {"loader_import_error": ImportError, "loader_error": ValueError}

    @classmethod
    def find_spec(cls, name, path=None, target=None):
        if name in cls.ERRORS:
            loader = Loader(cls.ERRORS[name]("loader"))
            return importlib.machinery.ModuleSpec(name, loader)
        if name == "finder_error":
            raise KeyError(name)


def frames(action):
    try:
        action()
    except Exception as exc:
        stack = traceback.extract_tb(exc.__traceback__)[2:]
        return type(exc).__name__, [
            (os.path.basename(frame.filename), frame.name) for frame in stack]


sys.meta_path.insert(0, Finder)
with tempfile.TemporaryDirectory() as folder:
    sys.path.insert(0, folder)
    for name, text in FILES.items():
        path = os.path.join(folder, name + ".py")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as file:
            file.write(text)

    names = [name.replace("/", ".") for name in FILES if "__" not in name]
    names += ["missing", "package.missing", "missing.child", "os.missing"]
    names += [*Finder.ERRORS, "finder_error"]
    for name in names:
        print(name)
        print("  ", frames(lambda: exec(f"import {name}")))
        print("  ", frames(lambda: __import__(name)))
        print("  ", frames(lambda: importlib.import_module(name)))
    print(frames(lambda: exec("from package import child")))
    print(frames(lambda: exec("from package import missing")))

    # An empty name fails before anything is looked up.
    sys.modules[""] = sys
    for name, level in (("", 0), ("", 1), ("", -1), (".", 0)):
        print(repr(name), level, frames(lambda: __import__(name, level=level)))
    del sys.modules[""]

    for options in ([], ["-v"]):
        run = subprocess.run(
            [sys.executable, *options, "-c", "import imports_failing"],
            env={**os.environ, "PYTHONPATH": folder}, text=True,
            capture_output=True)
        print(options, "importlib" in run.stderr.partition("Traceback")[2])
