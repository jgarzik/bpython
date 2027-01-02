#!/usr/bin/env python3
"""Compare individual upstream unittest outcomes in isolated processes."""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


class Outcomes(unittest.TestResult):
    """Retain repeated IDs and failures inside subtests."""

    def __init__(self, output):
        super().__init__()
        self.output = output

    def record(self, test, status, reason=""):
        # Some upstream cases store an InterpreterID on the instance.
        name = test.id() if callable(test.id) else unittest.TestCase.id(test)
        print(json.dumps((name, status, reason)), file=self.output, flush=True)

    def addSuccess(self, test):
        self.record(test, "pass")

    def addSkip(self, test, reason):
        self.record(test, "skip", reason)

    def addExpectedFailure(self, test, err):
        self.record(test, "xfail", self._exc_info_to_string(err, test))

    def addUnexpectedSuccess(self, test):
        self.record(test, "xpass")

    def addFailure(self, test, err):
        self.record(test, "fail", self._exc_info_to_string(err, test))

    def addError(self, test, err):
        self.record(test, "error", self._exc_info_to_string(err, test))

    def addSubTest(self, test, subtest, err):
        if err is not None:
            method = (
                self.addFailure
                if issubclass(err[0], test.failureException)
                else self.addError
            )
            method(subtest, err)


def worker(module, output):
    from test import support

    support.use_resources = ["cpu"]
    with open(output, "w", encoding="utf-8") as stream:
        try:
            suite = unittest.defaultTestLoader.loadTestsFromName(module)
        except unittest.SkipTest as exc:
            print(json.dumps((module, "skip", str(exc))), file=stream)
            return
        suite.run(Outcomes(stream))


def run(executable, module, directory, env, timeout):
    from run_cpython_tests import kill_group

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as work:
        result = directory / (module + ".jsonl")
        cmd = [
            executable,
            "-B",
            Path(__file__).resolve(),
            "--worker",
            module,
            result,
        ]
        with (directory / (module + ".log")).open("wb") as log:
            with subprocess.Popen(
                cmd,
                cwd=work,
                env=env,
                start_new_session=True,
                stdout=log,
                stderr=subprocess.STDOUT,
            ) as proc:
                try:
                    code = proc.wait(timeout)
                except subprocess.TimeoutExpired:
                    kill_group(proc)
                    code = None
        rows = []
        if result.exists():
            for line in result.read_bytes().splitlines():
                try:
                    rows.append(json.loads(line))
                except ValueError:
                    rows.append((module, "error", "incomplete result"))
        if code is None:
            rows.append((module, "timeout", str(timeout)))
        elif code:
            rows.append((module, "exit", str(code)))
        return rows or [(module, "empty", "")]


def difference(left, right):
    def counts(rows):
        return Counter((name, status) for name, status, _ in rows)

    a, b = counts(left), counts(right)
    return [sorted((a - b).elements()), sorted((b - a).elements())]


def compare(module, args, overlay):
    from run_cpython_tests import ROOT

    env = dict(os.environ, PYTHONPATH=str(overlay))
    if args.lib:
        env["PYTHONPATH"] += os.pathsep + str(args.lib)
    ref = run(
        sys.executable, module, args.output / "reference", env, args.timeout
    )
    env["PYTHONPATH"] = os.pathsep.join(map(str, (overlay, ROOT / "stdlib")))
    bp = run(
        args.bpython, module, args.output / "candidate", env, args.timeout
    )
    delta = difference(ref, bp)
    report = {"reference": ref, "candidate": bp, "difference": delta}
    (args.output / (module + ".json")).write_text(json.dumps(report))
    bad = {"timeout", "exit", "empty", "fail", "error", "xpass"}
    ok = not any(delta) and not any(row[1] in bad for row in bp)
    counts = Counter(row[1] for row in bp)
    print(module, dict(counts), "delta", *map(len, delta), flush=True)
    return {
        "module": module,
        "clean": ok,
        "matched": not any(delta),
        "reference": Counter(row[1] for row in ref),
        "candidate": counts,
        "reference_only": Counter(row[1] for row in delta[0]),
        "candidate_only": Counter(row[1] for row in delta[1]),
    }


def main():
    from run_cpython_tests import ROOT, coverage_suites, normalize_name

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("modules", nargs="*")
    parser.add_argument("--lib", type=Path, help="CPython 3.12 Lib directory")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--bpython", type=Path, default=ROOT / "bpython")
    parser.add_argument("--timeout", type=int, default=120)
    parser.add_argument("-j", type=int, default=4)
    args = parser.parse_args()
    args.bpython = args.bpython.resolve(strict=True)
    args.output = args.output.resolve()
    if sys.version_info[:2] != (3, 12):
        parser.error("run the comparison with CPython 3.12")
    if args.timeout < 1 or args.j < 1:
        parser.error("timeout and job count must be positive")
    if args.lib:
        args.lib = args.lib.resolve(strict=True)
    tests = ((args.lib or ROOT / "stdlib") / "test").resolve(strict=True)
    modules = sorted(set(map(normalize_name, args.modules)))
    if not modules:
        modules, _ = coverage_suites()
    if any(not all(p.isidentifier() for p in m.split(".")) for m in modules):
        parser.error("expected dotted module names")
    args.output.mkdir()
    for name in ("reference", "candidate"):
        (args.output / name).mkdir()
    # -B still reads old bytecode and subprocesses can write new files.
    # Keep test and grammar caches out of both source trees.
    with tempfile.TemporaryDirectory() as work:
        overlay = Path(work)
        shutil.copytree(
            tests,
            overlay / "test",
            ignore=shutil.ignore_patterns("__pycache__"),
        )
        shutil.copytree(
            ROOT / "stdlib/lib2to3",
            overlay / "lib2to3",
            ignore=shutil.ignore_patterns("*.pickle", "__pycache__"),
        )
        with ThreadPoolExecutor(args.j) as pool:
            results = list(
                pool.map(lambda m: compare(m, args, overlay), modules)
            )
    clean = sum(r["clean"] for r in results)
    skipped = sum(
        r["clean"] and set(r["candidate"]) == {"skip"} for r in results
    )
    summary = {"reference": sys.version, "modules": results}
    (args.output / "summary.json").write_text(json.dumps(summary, indent=2))
    print(
        f"{clean}/{len(results)} modules matched without failures, "
        f"including {skipped} with only skips"
    )
    return int(clean != len(results))


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        worker(*sys.argv[2:])
    else:
        sys.exit(main())
