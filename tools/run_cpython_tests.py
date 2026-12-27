#!/usr/bin/env python3
"""Run unmodified CPython 3.12 Lib/test modules under ./bpython -m unittest.

Usage:
    python3.12 tools/run_cpython_tests.py               # default curated suite
    python3.12 tools/run_cpython_tests.py test_bz2 test_lzma
    python3.12 tools/run_cpython_tests.py --timeout 60 --markdown
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_BPYTHON = ROOT / "bpython"

DEFAULT_SUITES = [
    "test.test_abc",
    "test.test_argparse",
    "test.test_atexit",
    "test.test_base64",
    "test.test_binascii",
    "test.test_binop",
    "test.test_bisect",
    "test.test_bool",
    "test.test_bufio",
    "test.test_bz2",
    "test.test_calendar",
    "test.test_cgi",
    "test.test_charmapcodec",
    "test.test_cmath",
    "test.test_cmd",
    "test.test_collections",
    "test.test_colorsys",
    "test.test_compare",
    "test.test_complex",
    "test.test_concurrent_futures.test_as_completed",
    "test.test_concurrent_futures.test_deadlock",
    "test.test_concurrent_futures.test_future",
    "test.test_concurrent_futures.test_init",
    "test.test_concurrent_futures.test_process_pool",
    "test.test_concurrent_futures.test_shutdown",
    "test.test_concurrent_futures.test_thread_pool",
    "test.test_concurrent_futures.test_wait",
    "test.test_configparser",
    "test.test_contains",
    "test.test_contextlib",
    "test.test_copy",
    "test.test_copyreg",
    "test.test_coroutines",
    "test.test_csv",
    "test.test_dataclasses",
    "test.test_dbm",
    "test.test_dbm_dumb",
    "test.test_dbm_gnu",
    "test.test_dbm_ndbm",
    "test.test_decorators",
    "test.test_defaultdict",
    "test.test_deque",
    "test.test_dict",
    "test.test_dictcomps",
    "test.test_dictviews",
    "test.test_difflib",
    "test.test_doctest",
    "test.test_dynamic",
    "test.test_email",
    "test.test_enum",
    "test.test_enumerate",
    "test.test_extcall",
    "test.test_fcntl",
    "test.test_filecmp",
    "test.test_fileinput",
    "test.test_float",
    "test.test_flufl",
    "test.test_fnmatch",
    "test.test_fork1",
    "test.test_format",
    "test.test_fractions",
    "test.test_ftplib",
    "test.test_functools",
    "test.test_gc",
    "test.test_genericalias",
    "test.test_genericpath",
    "test.test_getopt",
    "test.test_getpass",
    "test.test_glob",
    "test.test_global",
    "test.test_graphlib",
    "test.test_grp",
    "test.test_gzip",
    "test.test_hashlib",
    "test.test_heapq",
    "test.test_hmac",
    "test.test_html",
    "test.test_http_cookiejar",
    "test.test_http_cookies",
    "test.test_httplib",
    "test.test_imaplib",
    "test.test_imghdr",
    "test.test_index",
    "test.test_int_literal",
    "test.test_ipaddress",
    "test.test_iter",
    "test.test_iterlen",
    "test.test_itertools",
    "test.test_json",
    "test.test_keyword",
    "test.test_keywordonlyarg",
    "test.test_linecache",
    "test.test_list",
    "test.test_locale",
    "test.test_lzma",
    "test.test_mailbox",
    "test.test_metaclass",
    "test.test_mimetypes",
    "test.test_mmap",
    "test.test_module",
    "test.test_multiprocessing_fork.test_manager",
    "test.test_multiprocessing_fork.test_misc",
    "test.test_multiprocessing_fork.test_processes",
    "test.test_multiprocessing_fork.test_threads",
    "test.test_multiprocessing_forkserver.test_manager",
    "test.test_multiprocessing_forkserver.test_misc",
    "test.test_multiprocessing_forkserver.test_processes",
    "test.test_multiprocessing_forkserver.test_threads",
    "test.test_multiprocessing_main_handling",
    "test.test_multiprocessing_spawn.test_manager",
    "test.test_multiprocessing_spawn.test_misc",
    "test.test_multiprocessing_spawn.test_processes",
    "test.test_multiprocessing_spawn.test_threads",
    "test.test_netrc",
    "test.test_nntplib",
    "test.test_ntpath",
    "test.test_opcodes",
    "test.test_operator",
    "test.test_optparse",
    "test.test_pathlib",
    "test.test_patma",
    "test.test_pkg",
    "test.test_plistlib",
    "test.test_poplib",
    "test.test_positional_only_arg",
    "test.test_posixpath",
    "test.test_pow",
    "test.test_pprint",
    "test.test_property",
    "test.test_pstats",
    "test.test_pwd",
    "test.test_pyexpat",
    "test.test_queue",
    "test.test_quopri",
    "test.test_raise",
    "test.test_random",
    "test.test_range",
    "test.test_re",
    "test.test_readline",
    "test.test_reprlib",
    "test.test_robotparser",
    "test.test_sax",
    "test.test_sched",
    "test.test_scope",
    "test.test_secrets",
    "test.test_select",
    "test.test_set",
    "test.test_setcomps",
    "test.test_shelve",
    "test.test_shlex",
    "test.test_shutil",
    "test.test_signal",
    "test.test_slice",
    "test.test_smtplib",
    "test.test_sndhdr",
    "test.test_sort",
    "test.test_sqlite3",
    "test.test_ssl",
    "test.test_stat",
    "test.test_statistics",
    "test.test_string",
    "test.test_stringprep",
    "test.test_struct",
    "test.test_symtable",
    "test.test_telnetlib",
    "test.test_tempfile",
    "test.test_textwrap",
    "test.test_thread",
    "test.test_threadedtempfile",
    "test.test_threading_local",
    "test.test_threadsignals",
    "test.test_timeit",
    "test.test_tomllib",
    "test.test_tuple",
    "test.test_typing",
    "test.test_unary",
    "test.test_unicodedata",
    "test.test_unittest",
    "test.test_unpack",
    "test.test_unpack_ex",
    "test.test_urllib",
    "test.test_urllib2",
    "test.test_urllib_response",
    "test.test_urlparse",
    "test.test_uu",
    "test.test_uuid",
    "test.test_wave",
    "test.test_weakset",
    "test.test_with",
    "test.test_xdrlib",
    "test.test_xml_etree",
    "test.test_xml_etree_c",
    "test.test_xmlrpc",
    "test.test_yield_from",
    "test.test_zipfile",
    "test.test_zlib",
    "test.test_zoneinfo",
]

RAN_RE = re.compile(r"^Ran\s+(\d+)\s+tests?\s+in\s+([0-9.]+)s", re.MULTILINE)
FAIL_RE = re.compile(r"failures=(\d+)")
ERR_RE = re.compile(r"errors=(\d+)")
SKIP_RE = re.compile(r"skipped=(\d+)")


def normalize_name(name: str) -> str:
    if name.startswith("test."):
        return name
    return f"test.{name}"


def run_one(bpython: Path, mod: str, timeout: int) -> dict:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT / "stdlib")
    runner = (
        "import sys, test.support as _s, unittest; "
        "_s.use_resources = ['cpu']; "
        "unittest.main(module=None, argv=['unittest', sys.argv[1]])"
    )
    t0 = time.monotonic()
    try:
        proc = subprocess.run(
            [str(bpython), "-B", "-c", runner, mod],
            cwd=str(ROOT),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=timeout,
        )
        elapsed = time.monotonic() - t0
        out = (proc.stdout or "") + "\n" + (proc.stderr or "")
        matches = list(RAN_RE.finditer(out))
        if not matches:
            tail = [ln for ln in out.strip().splitlines() if ln.strip()][-3:]
            return {
                "mod": mod,
                "status": f"CRASH({proc.returncode})",
                "ran": 0,
                "passed": 0,
                "skipped": 0,
                "failures": 0,
                "errors": 0,
                "elapsed": elapsed,
                "note": " | ".join(tail)[:140],
            }
        m = matches[-1]
        ran = int(m.group(1))
        tail_block = out[m.end():]
        fails = int(FAIL_RE.search(tail_block).group(1)) if FAIL_RE.search(tail_block) else 0
        errs = int(ERR_RE.search(tail_block).group(1)) if ERR_RE.search(tail_block) else 0
        skips = int(SKIP_RE.search(tail_block).group(1)) if SKIP_RE.search(tail_block) else 0
        passed = max(0, ran - fails - errs - skips)
        status = "OK" if proc.returncode == 0 else "FAIL"
        return {
            "mod": mod,
            "status": status,
            "ran": ran,
            "passed": passed,
            "skipped": skips,
            "failures": fails,
            "errors": errs,
            "elapsed": elapsed,
            "note": "",
        }
    except subprocess.TimeoutExpired:
        return {
            "mod": mod,
            "status": "TIMEOUT",
            "ran": 0,
            "passed": 0,
            "skipped": 0,
            "failures": 0,
            "errors": 0,
            "elapsed": float(timeout),
            "note": f"timed out after {timeout}s",
        }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("modules", nargs="*", help="CPython test modules (default: curated Milestone 5 suite)")
    ap.add_argument("--bpython", type=Path, default=DEFAULT_BPYTHON)
    ap.add_argument("--timeout", type=int, default=90)
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--markdown", action="store_true", help="Print a Markdown summary table")
    args = ap.parse_args()

    suites = [normalize_name(m) for m in args.modules] if args.modules else DEFAULT_SUITES
    results: dict[str, dict] = {}
    with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as ex:
        futs = {ex.submit(run_one, args.bpython, m, args.timeout): m for m in suites}
        for f in as_completed(futs):
            r = f.result()
            results[r["mod"]] = r

    ordered = [results[m] for m in suites]
    tot_ran = sum(r["ran"] for r in ordered)
    tot_pass = sum(r["passed"] for r in ordered)
    tot_skip = sum(r["skipped"] for r in ordered)
    tot_fail = sum(r["failures"] for r in ordered)
    tot_err = sum(r["errors"] for r in ordered)

    if args.markdown:
        print("| Module | Passed | Skipped | Failures | Errors | Time |")
        print("|--------|-------:|--------:|---------:|-------:|-----:|")
        for r in ordered:
            extra = f" ({r['status']})" if r["status"] not in ("OK", "FAIL") else ""
            print(
                f"| `{r['mod']}` | {r['passed']} | {r['skipped']} | "
                f"{r['failures']} | {r['errors']} | {r['elapsed']:.2f}s{extra} |"
            )
        print(
            f"| **Total ({len(ordered)} suites)** | **{tot_pass}** | **{tot_skip}** | "
            f"**{tot_fail}** | **{tot_err}** | — |"
        )
    else:
        print(f"{'Module':<24} {'Status':<10} {'Pass':>6} {'Skip':>6} {'Fail':>6} {'Err':>6} {'Time':>7}")
        print("-" * 72)
        for r in ordered:
            print(
                f"{r['mod']:<24} {r['status']:<10} {r['passed']:>6} "
                f"{r['skipped']:>6} {r['failures']:>6} {r['errors']:>6} {r['elapsed']:>6.2f}s"
            )
            if r["note"]:
                print(f"    note: {r['note']}")
        print("-" * 72)
        print(
            f"{'TOTAL':<24} {'':<10} {tot_pass:>6} {tot_skip:>6} "
            f"{tot_fail:>6} {tot_err:>6} ({tot_ran} ran)"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
