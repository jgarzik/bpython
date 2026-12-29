#!/usr/bin/env python3
"""Reproducible release benchmark runner comparing ./bpython against CPython 3.12.

Measures startup, compilation, multi-threaded scaling, and 7 single-threaded
compute workloads (interleaved, median of N runs), printing host and toolchain
metadata so published numbers in README.md and doc/experiments.md can always be
reproduced from a clean checkout.

Usage:
    python3.12 tools/bench.py [--rounds 5] [--bpython ./bpython] [--json]
"""

import argparse
import json
import math
import os
import platform
import re
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

COMPUTE_WORKLOADS = [
    "dict_list",
    "str_fmt",
    "gen_itertools",
    "int_loop",
    "oop_dispatch",
    "float_math",
    "fib_rec",
]

WORKLOADS = {
    "startup_py": ("direct .py, full importlib + TextIOWrapper", "pass\n"),
    "compile_100fn": (
        "compile + run 100 funcs",
        "\n".join(f"def f{i}(x): return x + {i}" for i in range(100))
        + "\ns = 0\nfor i in range(100): s += globals()[f'f{i}'](i)\nassert s == 9900\n",
    ),
    "mt_4threads": (
        "4 pure-Python OS threads, 300k iters/thread",
        """import threading
def work(out, idx):
    s = 0
    for i in range(300_000):
        s += i & 7
    out[idx] = s
res = [0] * 4
ts = [threading.Thread(target=work, args=(res, k)) for k in range(4)]
for t in ts: t.start()
for t in ts: t.join()
assert sum(res) == 4_200_000
""",
    ),
    "dict_list": (
        "50k dict/list comprehension",
        """d = {i: i * 2 for i in range(50_000)}
xs = [d[i] for i in range(50_000) if (i & 1) == 0]
assert len(xs) == 25_000
""",
    ),
    "str_fmt": (
        "25k f-string formatting",
        """s = 0
for i in range(25_000):
    t = f"item-{i:05d}:{i * 3}"
    s += len(t)
assert s > 0
""",
    ),
    "gen_itertools": (
        "200k generator + islice",
        """import itertools
def gen():
    i = 0
    while True:
        yield i * 2 + 1
        i += 1
s = sum(itertools.islice(gen(), 200_000))
assert s == 200_000 * 200_000
""",
    ),
    "int_loop": (
        "1M integer loop",
        """s = 0
for i in range(1_000_000):
    s += i
assert s == 499_999_500_000
""",
    ),
    "oop_dispatch": (
        "150k method calls",
        """class Counter:
    def __init__(self):
        self.n = 0
    def bump(self, d):
        self.n += d
c = Counter()
for i in range(150_000):
    c.bump(1)
assert c.n == 150_000
""",
    ),
    "float_math": (
        "150k sin + sqrt",
        """import math
sin = math.sin
sqrt = math.sqrt
s = 0.0
for i in range(1, 150_001):
    s += sin(i * 0.001) + sqrt(i)
assert s > 0.0
""",
    ),
    "fib_rec": (
        "fib(26) recursive",
        """def fib(n):
    if n < 2:
        return n
    return fib(n - 1) + fib(n - 2)
assert fib(26) == 121393
""",
    ),
    # Function-level variants: the same loops inside a function, where
    # CPython specializes name/attribute lookups (review finding 4).
    "dict_list_fn": (
        "50k dict/list comprehension, in function",
        """def run():
    d = {i: i * 2 for i in range(50_000)}
    xs = [d[i] for i in range(50_000) if (i & 1) == 0]
    assert len(xs) == 25_000
run()
""",
    ),
    "str_fmt_fn": (
        "25k f-string formatting, in function",
        """def run():
    s = 0
    for i in range(25_000):
        t = f"item-{i:05d}:{i * 3}"
        s += len(t)
    assert s > 0
run()
""",
    ),
    "int_loop_fn": (
        "1M integer loop, in function",
        """def run():
    s = 0
    for i in range(1_000_000):
        s += i
    assert s == 499_999_500_000
run()
""",
    ),
    "oop_dispatch_fn": (
        "150k method calls, in function",
        """class Counter:
    def __init__(self):
        self.n = 0
    def bump(self, d):
        self.n += d
def run():
    c = Counter()
    for i in range(150_000):
        c.bump(1)
    assert c.n == 150_000
run()
""",
    ),
    "float_math_fn": (
        "150k sin + sqrt, in function",
        """import math
def run():
    sin = math.sin
    sqrt = math.sqrt
    s = 0.0
    for i in range(1, 150_001):
        s += sin(i * 0.001) + sqrt(i)
    assert s > 0.0
run()
""",
    ),
    # Single-operation costs (review finding 2 table).
    "op_swap": (
        "500k tuple swap",
        """def run():
    a, b = 1, 2
    for _ in range(500_000):
        a, b = b, a
    assert (a, b) == (1, 2)
run()
""",
    ),
    "op_slots": (
        "300k __slots__ reads",
        """class P:
    __slots__ = ("x",)
def run():
    ps = [P() for _ in range(1000)]
    for p in ps:
        p.x = 1
    s = 0
    for _ in range(300):
        for p in ps:
            s += p.x
    assert s == 300_000
run()
""",
    ),
    "op_append": (
        "500k list.append",
        """def run():
    xs = []
    ap = xs.append
    for i in range(500_000):
        ap(i)
    assert len(xs) == 500_000
run()
""",
    ),
    "op_subscript": (
        "500k list subscript",
        """def run():
    xs = list(range(1000))
    s = 0
    for _ in range(500):
        for i in range(1000):
            s += xs[i]
    assert s == 500 * 499_500
run()
""",
    ),
    "op_dictget": (
        "500k dict subscript",
        """def run():
    d = {i: i * 2 for i in range(1000)}
    s = 0
    for _ in range(500):
        for i in range(1000):
            s += d[i]
    assert s == 500 * 999_000
run()
""",
    ),
    "op_call": (
        "300k plain function calls",
        """def f(x):
    return x + 1
def run():
    s = 0
    for i in range(300_000):
        s += f(i)
    assert s == 300_000 * 300_001 // 2
run()
""",
    ),
    "op_intadd": (
        "1M integer adds",
        """def run():
    s = 0
    for i in range(1_000_000):
        s = s + i + 1
    assert s > 0
run()
""",
    ),
}


def read_toolchain():
    pkg = (ROOT / "package.blood").read_text(encoding="utf-8")
    m = re.search(r'^\s*toolchain:\s*"([^"]+)"', pkg, re.M)
    return m.group(1) if m else "unknown"


def git_head():
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"], cwd=str(ROOT), text=True
        ).strip()
    except Exception:
        return "unknown"


def run_once(exe, path):
    t0 = time.perf_counter()
    proc = subprocess.run(
        [str(exe), str(path)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    dt = (time.perf_counter() - t0) * 1000.0
    if proc.returncode != 0:
        raise RuntimeError(
            f"{exe} {path} failed ({proc.returncode}): "
            f"{proc.stderr.decode('utf-8', 'replace')}"
        )
    return dt


def measure(bpython, cpython, path, rounds):
    # Warmup once on each interpreter.
    run_once(bpython, path)
    run_once(cpython, path)
    bp_times = []
    cp_times = []
    for _ in range(rounds):
        bp_times.append(run_once(bpython, path))
        cp_times.append(run_once(cpython, path))
    return statistics.median(bp_times), statistics.median(cp_times)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--rounds", type=int, default=5)
    ap.add_argument("--bpython", default=str(ROOT / "bpython"))
    ap.add_argument("--cpython", default=sys.executable)
    ap.add_argument("--json", action="store_true", dest="as_json")
    args = ap.parse_args()

    if args.rounds < 1:
        sys.exit("bench.py: --rounds must be >= 1")
    bpython = Path(args.bpython).resolve()
    if not bpython.exists():
        sys.exit(f"bench.py: missing {bpython}; run `blood build --release -o bpython`")

    cpython = args.cpython
    cp_ver = subprocess.check_output([cpython, "--version"], text=True).strip()
    meta = {
        "commit": git_head(),
        "blood_toolchain": read_toolchain(),
        "cpython": cp_ver,
        "platform": f"{platform.system()} {platform.machine()}",
        "cpus": os.cpu_count(),
        "rounds": args.rounds,
    }

    rows = []
    with tempfile.TemporaryDirectory(prefix="bpython_bench_") as td:
        tdir = Path(td)
        # startup_py and startup_pyc share the same trivial script.
        py_startup = tdir / "startup_py.py"
        py_startup.write_text(WORKLOADS["startup_py"][1], encoding="utf-8")
        pyc_startup = tdir / "startup_pyc.pyc"
        subprocess.check_call(
            [
                cpython,
                "-c",
                "import py_compile, sys; py_compile.compile(sys.argv[1], cfile=sys.argv[2], doraise=True)",
                str(py_startup),
                str(pyc_startup),
            ]
        )

        order = ["startup_py", "startup_pyc"] + [
            k for k in WORKLOADS if k != "startup_py"
        ]
        for name in order:
            if name == "startup_pyc":
                desc = ".pyc"
                path = pyc_startup
            elif name == "startup_py":
                desc = WORKLOADS[name][0]
                path = py_startup
            else:
                desc, src = WORKLOADS[name]
                path = tdir / f"{name}.py"
                path.write_text(src, encoding="utf-8")
            bp_ms, cp_ms = measure(bpython, cpython, path, args.rounds)
            speedup = cp_ms / bp_ms
            rows.append({
                "name": name,
                "desc": desc,
                "bpython_ms": round(bp_ms, 2),
                "cpython_ms": round(cp_ms, 2),
                "speedup": round(speedup, 2),
            })

    def geomean_of(names):
        vals = [r["speedup"] for r in rows if r["name"] in names]
        return math.exp(sum(math.log(x) for x in vals) / len(vals))

    geomean = geomean_of(COMPUTE_WORKLOADS)
    fn_names = [n for n in WORKLOADS if n.endswith("_fn")]
    op_names = [n for n in WORKLOADS if n.startswith("op_")]
    fn_geomean = geomean_of(fn_names)
    op_geomean = geomean_of(op_names)

    if args.as_json:
        print(json.dumps({"meta": meta, "rows": rows,
                          "compute_geomean": round(geomean, 2),
                          "fn_geomean": round(fn_geomean, 2),
                          "op_geomean": round(op_geomean, 2)}, indent=2))
        return

    print(
        f"# bpython benchmark ({meta['platform']}, {meta['cpus']} CPUs, "
        f"Blood {meta['blood_toolchain']}, {meta['cpython']}, "
        f"commit {meta['commit']}, median of {meta['rounds']} runs)"
    )
    print()
    print("| Workload | bpython | CPython 3.12 | Speedup |")
    print("|----------|---------|--------------|---------|")
    for r in rows:
        sp = f"**{r['speedup']:.2f}x**" if r["speedup"] >= 1.0 else f"{r['speedup']:.2f}x"
        print(
            f"| `{r['name']}` ({r['desc']}) | {r['bpython_ms']:.2f} ms | "
            f"{r['cpython_ms']:.2f} ms | {sp} |"
        )
    print(f"| **7-workload single-threaded compute geomean** | — | — | **{geomean:.2f}x** |")
    print(f"| **function-level geomean** | — | — | **{fn_geomean:.2f}x** |")
    print(f"| **single-operation geomean** | — | — | **{op_geomean:.2f}x** |")


if __name__ == "__main__":
    main()
