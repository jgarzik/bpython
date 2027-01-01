"""Main scripts use source, even with a cache or a zip-like suffix."""
import py_compile
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path


def run(path):
    result = subprocess.run(
        [sys.executable, "-S", str(path)],
        capture_output=True,
        text=True,
        timeout=10,
    )
    print(result.returncode, result.stdout.strip())


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    main = root / "script.py"
    main.write_text("print('old')\n")
    cache = py_compile.compile(
        str(main),
        invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH,
        doraise=True,
    )
    main.write_text("print('new')\n")
    run(main)
    run(cache)
    compiled = Path(cache)
    compiled.write_bytes(compiled.read_bytes()[:16])
    run(main)

    for name in ("plain.pyz", "plain.zip"):
        script = root / name
        script.write_text("print('plain')\n")
        run(script)

    for prefix in (b"", b"#!/usr/bin/env python3\n"):
        app = root / "app"
        app.write_bytes(prefix)
        with zipfile.ZipFile(app, "a") as archive:
            archive.writestr("__main__.py", "print('zipapp')\n")
            archive.comment = b"comment"
        run(app)
