"""Checks the nis module over a stand-in libnsl: ./bpython tests/ffi/nis_test.py

The reference Pythons are built without nis, so the differential tests
cannot compare it. The expected results were taken from CPython's own
nismodule.c, built against the same kind of library.
"""
import os
import subprocess
import sys
import tempfile
import warnings

SOURCE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fake_nsl.c")


def run_with_stand_in():
    with tempfile.TemporaryDirectory() as folder:
        library = os.path.join(folder, "libnsl.so.3")
        subprocess.run(
            ["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-shared",
             "-fPIC", "-o", library, SOURCE], check=True)
        env = {**os.environ, "LD_LIBRARY_PATH": folder}
        env.pop("FAKE_NIS_DOMAIN", None)
        command = [sys.executable, os.path.abspath(__file__), "child"]
        return subprocess.run(command, env=env).returncode


def check(expected, function, *args, **kwargs):
    try:
        result = function(*args, **kwargs)
    except Exception as exc:
        result = repr(exc)
    assert result == expected, (function.__name__, args, kwargs, result)


def run_checks():
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        import nis
    assert [str(entry.message) for entry in caught] == [
        "'nis' is deprecated and slated for removal in Python 3.13"]

    check("error('no domain set')", nis.get_default_domain)
    check("error('no domain set')", nis.cat, "passwd")
    os.environ["FAKE_NIS_DOMAIN"] = "dom"
    check("dom", nis.get_default_domain)

    users = {"ann": "ann:x:1", "b\udce9": "caf\udce9"}
    check(users, nis.cat, "passwd")
    check(users, nis.cat, map="passwd.byname", domain="dom")
    check({"root": "ann"}, nis.cat, "aliases")
    check({"k\0k": "v\0v"}, nis.cat, "odd")
    check("error('no such map')", nis.cat, "none")
    check("error('no such domain')", nis.cat, "odd", "other")

    check("ann:x:1", nis.match, "ann", "passwd")
    check("caf\udce9", nis.match, "b\udce9", "passwd")
    check("ann", nis.match, "root", "aliases")
    check("v\0v", nis.match, "k\0k", "odd")
    check("error('no such key')", nis.match, "bob", "passwd")
    check("ValueError('embedded null character')", nis.match, "a", "b\0")

    check(["passwd.byname", "mail.aliases", "odd"], nis.maps)
    check("error('No NIS master found for any map')", nis.maps, "other")
    print("nis: ok")


if sys.argv[1:] == ["child"]:
    run_checks()
else:
    sys.exit(run_with_stand_in())
