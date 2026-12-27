# End-to-end offline 3rd-party pure-Python package workflow:
# create venv with bundled ensurepip (pip), install a pure-Python wheel
# with `pip install --no-index --no-deps`, import it, and verify
# sys.prefix/base_prefix, sysconfig venv scheme, importlib.metadata, and .pyc.
import os
import subprocess
import sys
import tempfile
import zipfile

env = {
    k: v
    for k, v in os.environ.items()
    if k not in ("PYTHONDONTWRITEBYTECODE", "PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV")
    and not k.startswith("PIP_")
}
env["PIP_CONFIG_FILE"] = os.devnull

with tempfile.TemporaryDirectory() as td:
    venv_dir = os.path.join(td, "env")
    r = subprocess.run(
        [sys.executable, "-m", "venv", venv_dir],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    vpy = os.path.join(venv_dir, "bin", "python")
    assert os.path.exists(vpy), os.listdir(os.path.join(venv_dir, "bin"))

    # Build a minimal valid PEP 427 pure-Python wheel offline.
    whl_path = os.path.join(td, "demo_pkg-1.2.3-py3-none-any.whl")
    with zipfile.ZipFile(whl_path, "w") as zf:
        zf.writestr(
            "demo_pkg/__init__.py",
            "def greet(name):\n    return f'hello {name}'\n",
        )
        zf.writestr(
            "demo_pkg-1.2.3.dist-info/METADATA",
            "Metadata-Version: 2.1\nName: demo-pkg\nVersion: 1.2.3\n",
        )
        zf.writestr(
            "demo_pkg-1.2.3.dist-info/WHEEL",
            "Wheel-Version: 1.0\nGenerator: test\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
        )
        zf.writestr("demo_pkg-1.2.3.dist-info/RECORD", "")

    r_inst = subprocess.run(
        [
            vpy, "-m", "pip", "install",
            "--no-index", "--no-deps", "--no-cache-dir",
            "--disable-pip-version-check", "--quiet", whl_path,
        ],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )

    check_code = (
        "import importlib.metadata as im, os, sys, sysconfig, demo_pkg\n"
        "assert sys.prefix != sys.base_prefix, (sys.prefix, sys.base_prefix)\n"
        "assert os.path.realpath(sys.prefix) == os.path.realpath(sys.argv[1])\n"
        "assert sysconfig.get_preferred_scheme('prefix') == 'venv'\n"
        "assert demo_pkg.greet('bpython') == 'hello bpython'\n"
        "assert im.version('demo-pkg') == '1.2.3'\n"
        "assert not sys.dont_write_bytecode\n"
        "assert demo_pkg.__cached__ and os.path.exists(demo_pkg.__cached__)\n"
        "print('venv_pip_wheel_ok', im.version('demo-pkg'))\n"
    )
    r_chk = subprocess.run(
        [vpy, "-c", check_code, venv_dir],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    print(r_chk.stdout.strip())
