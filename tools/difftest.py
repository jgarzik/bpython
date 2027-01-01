#!/usr/bin/env python3
"""Differential tests: run each tests/test_*.py under CPython 3.12 and
under bpython, and compare standard output and exit status.

    python3.12 tools/difftest.py            # run all, enforce the floor
    python3.12 tools/difftest.py NAME...    # run the named tests, verbose
    python3.12 tools/difftest.py --gaps DIR # report cases outside the floor
    python3.12 tools/difftest.py --update   # rewrite tests/passing.txt

tests/passing.txt lists the tests that must pass. A listed test that
fails is a regression and makes the run fail; an unlisted test that
passes is reported so the list can be extended with --update.
"""

import argparse
import concurrent.futures
import difflib
import os
from pathlib import Path
import py_compile
import shutil
import signal
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESTS = os.path.join(ROOT, "tests")
FLOOR = os.path.join(TESTS, "passing.txt")
TIMEOUT = 60
PRLIMIT = shutil.which("prlimit")
CPY_AS_LIMIT = 3 << 30      # 3 GiB soft cap prevents 8+ GiB fuzz spikes
BPY_AS_LIMIT = 3 << 30      # 3 GiB soft cap (1 GiB World.mem + runtime)
CRASH_SIGNALS = {
    -signal.SIGSEGV,
    -signal.SIGBUS,
    -signal.SIGILL,
    -signal.SIGABRT,
    -signal.SIGFPE,
}


def run(argv, as_limit=None):
    """Standard output and exit status of a command, or the reason it
    could not finish."""
    if PRLIMIT and as_limit is not None:
        argv = [PRLIMIT, f"--as={as_limit}:", "--", *argv]
    p = subprocess.Popen(argv, cwd=TESTS, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, stdin=subprocess.DEVNULL,
                         start_new_session=True)
    try:
        out, err = p.communicate(timeout=TIMEOUT)
        return out, p.returncode, err
    except subprocess.TimeoutExpired:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except OSError:
            p.kill()
        p.communicate()
        return b"", "timeout", b""
    finally:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except OSError:
            pass


def run_case(name, bpython, no_pyc=False):
    """Returns (name, passed, report); passed is None for a test that
    cannot be judged."""
    src = os.path.join(TESTS, name + ".py")
    if no_pyc:
        try:
            with open(src, "rb") as f:
                compile(f.read(), src, "exec")
        except SyntaxError as e:
            return name, False, f"does not compile: {e.msg}"
        cpy_argv = [sys.executable, "-B", src]
        bpy_argv = [bpython, "-B", src]
    else:
        try:
            py_compile.compile(src, doraise=True)
        except py_compile.PyCompileError as e:
            return name, False, f"does not compile: {e.msg.strip()}"
        cpy_argv = [sys.executable, src]
        bpy_argv = [bpython, src]
    want_out, want_rc, want_err = run(cpy_argv, CPY_AS_LIMIT)
    if (want_rc != 0 and b"Traceback (most recent call last)" in want_err) \
            or want_rc in CRASH_SIGNALS:
        # Not a usable reference: bpython failing or crashing too would look
        # like agreement.
        return name, None, "fails under CPython"
    got_out, got_rc, got_err = run(bpy_argv, BPY_AS_LIMIT)
    if (want_out, want_rc) == (got_out, got_rc):
        return name, True, ""
    report = []
    if want_rc != got_rc:
        report.append(f"exit status: want {want_rc}, got {got_rc}")
    diff = difflib.unified_diff(
        want_out.decode("utf-8", "replace").splitlines(),
        got_out.decode("utf-8", "replace").splitlines(),
        "cpython", "bpython", lineterm="", n=1)
    report.extend(list(diff)[:20])
    tail = got_err.decode("utf-8", "replace").strip().splitlines()[-6:]
    report.extend("stderr: " + line for line in tail)
    return name, False, "\n".join(report)


def compile_helpers():
    """Precompiles helper modules and packages imported by the tests to
    speed up parallel runs. A helper that does not compile is left alone:
    some are broken on purpose."""
    for folder, dirs, files in os.walk(TESTS):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        for f in files:
            is_test = folder == TESTS and f.startswith("test_")
            if f.endswith(".py") and not is_test:
                try:
                    py_compile.compile(os.path.join(folder, f), doraise=True)
                except (py_compile.PyCompileError, OSError):
                    pass  # The tests that import it show what is wrong.


def all_cases():
    return sorted(f[:-3] for f in os.listdir(TESTS)
                  if f.startswith("test_") and f.endswith(".py"))


def read_floor():
    if not os.path.exists(FLOOR):
        return set()
    with open(FLOOR) as f:
        return {line.strip() for line in f if line.strip()}


def clear_test_pycache():
    for root, dirs, _ in os.walk(TESTS):
        if "__pycache__" in dirs:
            shutil.rmtree(os.path.join(root, "__pycache__"), ignore_errors=True)
            dirs.remove("__pycache__")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("names", nargs="*", help="tests to run (default: all)")
    ap.add_argument("--bpython", default=os.path.join(ROOT, "bpython"))
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--update", action="store_true",
                      help="rewrite tests/passing.txt from this run")
    mode.add_argument("--gaps", type=Path, metavar="DIR",
                      help="run unlisted tests and save each diff in a new DIR")
    ap.add_argument("-j", "--jobs", type=int, default=os.cpu_count())
    ap.add_argument("--progress", action="store_true",
                    help="print periodic progress and slow test notices")
    ap.add_argument("--no-pyc", action="store_true",
                    help="do not precompile tests/helpers; pass -B to run from .py")
    args = ap.parse_args()
    if sys.version_info[:2] != (3, 12):
        sys.exit("difftest: run with python3.12; bpython reads 3.12 bytecode")
    if not os.path.exists(args.bpython):
        sys.exit(f"difftest: {args.bpython} not found; build it first")

    floor = read_floor()
    names = [n.removesuffix(".py") for n in args.names] or all_cases()
    if args.gaps:
        if args.names:
            ap.error("--gaps selects all unlisted tests and takes no names")
        names = [n for n in names if n not in floor]
        try:
            args.gaps.mkdir()
        except OSError as exc:
            ap.error(str(exc))

    no_pyc = args.no_pyc or sys.dont_write_bytecode
    if no_pyc:
        clear_test_pycache()
    else:
        compile_helpers()
    results = []
    start = time.monotonic()
    with concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
        futures = [pool.submit(run_case, n, args.bpython, no_pyc)
                   for n in names]
        for future in concurrent.futures.as_completed(futures):
            name, ok, report = future.result()
            if args.gaps and ok is False:
                (args.gaps / name).write_text(report + "\n", encoding="utf-8")
            results.append((name, ok, report))
            done = len(results)
            if args.progress and (done % 200 == 0 or done == len(names)):
                elapsed = time.monotonic() - start
                print(f"[{done}/{len(names)}] {elapsed:.1f}s "
                      f"(latest: {name})", flush=True)
    results.sort(key=lambda r: r[0])

    passed = {n for n, ok, _ in results if ok}
    unusable = sorted(n for n, ok, _ in results if ok is None)
    regressions = sorted(n for n, ok, _ in results if ok is False and n in floor)
    gained = sorted(passed - floor)
    for name, ok, report in results:
        if ok is False and (args.names or name in floor):
            print(f"FAIL {name}\n{report}\n")
    if args.gaps:
        count = len(results) - len(unusable) - len(passed)
        print(f"{count} differences written to {args.gaps}")
    if unusable:
        print("skipped, fail under CPython: " + " ".join(unusable))
    if args.update and not args.names:
        with open(FLOOR, "w") as f:
            f.writelines(n + "\n" for n in sorted(passed))
        print(f"wrote {len(passed)} names to tests/passing.txt")
    elif gained:
        print("passing but not listed: " + " ".join(gained))
    print(f"{len(passed)} of {len(results) - len(unusable)} passed, "
          f"{len(regressions)} regression(s)")
    return 1 if regressions or (args.names and len(passed) != len(names)) \
        else 0


if __name__ == "__main__":
    sys.exit(main())
