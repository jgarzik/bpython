#!/usr/bin/env python3.12
"""pyperformance parity harness.

Runs a fixed 29-program subset through real pyperf (via pyperformance)
on CPython and on bpython, pinned to one core, and reports the ratio
geomean. Startup is measured separately by tools/bench.py; these
numbers are user cycles for the benchmark loops only.

Usage: python3.12 tools/bench_perf.py [--fast] [--output DIR]
Requires: pyperf + pyperformance (pip install --break-system-packages
pyperf pyperformance), perf, taskset.
"""
import argparse
import json
import os
import statistics
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# The 29 programs from the 2026-12-29 parity review, minus the two
# that did not run and three slow ones.
SUBSET = [
    "pidigits", "spectral_norm", "nbody", "richards", "fannkuch",
    "json_dumps", "raytrace", "deltablue", "telco", "go", "float",
    "comprehensions", "generators", "deepcopy", "gc_collect",
    "gc_traversal", "chaos", "hexiom", "async_generators",
    "coroutines", "base64", "coverage", "crypto_pyaes", "docutils",
    "html5lib", "django_template", "genshi", "chameleon",
]


def run_one(py, out, fast):
    Path(out).unlink(missing_ok=True)
    cmd = ["pyperformance", "run", "-p", str(py), "-o", str(out),
           "--affinity", "0", "-b", ",".join(SUBSET)]
    if fast:
        cmd.append("--fast")
    subprocess.run(cmd, check=True, cwd=ROOT)


def medians(path):
    data = json.loads(Path(path).read_text())
    out = {}
    for bench in data["benchmarks"]:
        name = bench["metadata"]["name"]
        vals = [v for run in bench["runs"] for v in run.get("values", [])]
        out[name] = statistics.median(vals)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fast", action="store_true")
    ap.add_argument("--output", default="/tmp/perf-baseline")
    ap.add_argument("--bpython", default=str(ROOT / "bpython"))
    ap.add_argument("--cpython", default=__import__("shutil").which("python3.12"))
    args = ap.parse_args()
    outdir = Path(args.output)
    outdir.mkdir(parents=True, exist_ok=True)
    base = outdir / "cpython.json"
    changed = outdir / "bpython.json"
    run_one(args.cpython, base, args.fast)
    run_one(args.bpython, changed, args.fast)
    bm, cm = medians(base), medians(changed)
    ratios = []
    print(f"{'benchmark':24s} {'cpython s':>12s} {'bpython s':>12s} {'ratio':>8s}")
    for name in SUBSET:
        if name not in bm or name not in cm:
            print(f"{name:24s} {'MISSING':>12s}")
            continue
        r = bm[name] / cm[name]
        ratios.append(r)
        print(f"{name:24s} {bm[name]:12.4f} {cm[name]:12.4f} {r:8.3f}x")
    if ratios:
        geo = 2 ** (sum(__import__("math").log2(r) for r in ratios) / len(ratios))
        print(f"\ngeomean ({len(ratios)} programs): {geo:.3f}x")
    return 0


if __name__ == "__main__":
    sys.exit(main())
