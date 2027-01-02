#!/usr/bin/env python3
"""Run unmodified CPython 3.12 Lib/test modules under ./bpython -m unittest.

Usage:
    python3.12 tools/run_cpython_tests.py               # default curated suite
    python3.12 tools/run_cpython_tests.py --coverage   # full module inventory
    python3.12 tools/run_cpython_tests.py test_bz2 test_lzma
    python3.12 tools/run_cpython_tests.py --timeout 60 --markdown
    python3.12 tools/run_cpython_tests.py --update      # rewrite the known list

tests/cpython_known_failures.txt lists the tests that are known to fail, and
the suites that are known to crash. The exit status is 1 if any other fails.
"""
from __future__ import annotations

import argparse
import contextlib
import os
import re
import shutil
import signal
import subprocess
import sys
import sysconfig
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_BPYTHON = ROOT / "bpython"
KNOWN_FAILURES = ROOT / "tests" / "cpython_known_failures.txt"

DEFAULT_SUITES = [
    "test.test___all__",
    "test.test__opcode",
    "test.test_abc",
    "test.test_abstract_numbers",
    "test.test_aifc",
    "test.test_argparse",
    "test.test_array",
    "test.test_ast",
    "test.test_asyncgen",
    "test.test_asyncio.test_base_events",
    "test.test_asyncio.test_buffered_proto",
    "test.test_asyncio.test_context",
    "test.test_asyncio.test_eager_task_factory",
    "test.test_asyncio.test_events",
    "test.test_asyncio.test_futures",
    "test.test_asyncio.test_futures2",
    "test.test_asyncio.test_locks",
    "test.test_asyncio.test_pep492",
    "test.test_asyncio.test_proactor_events",
    "test.test_asyncio.test_protocols",
    "test.test_asyncio.test_queues",
    "test.test_asyncio.test_runners",
    "test.test_asyncio.test_selector_events",
    "test.test_asyncio.test_sendfile",
    "test.test_asyncio.test_server",
    "test.test_asyncio.test_sock_lowlevel",
    "test.test_asyncio.test_ssl",
    "test.test_asyncio.test_sslproto",
    "test.test_asyncio.test_staggered",
    "test.test_asyncio.test_streams",
    "test.test_asyncio.test_subprocess",
    "test.test_asyncio.test_taskgroups",
    "test.test_asyncio.test_tasks",
    "test.test_asyncio.test_threads",
    "test.test_asyncio.test_timeouts",
    "test.test_asyncio.test_transports",
    "test.test_asyncio.test_unix_events",
    "test.test_asyncio.test_waitfor",
    "test.test_atexit",
    "test.test_audioop",
    "test.test_audit",
    "test.test_augassign",
    "test.test_base64",
    "test.test_baseexception",
    "test.test_bdb",
    "test.test_bigmem",
    "test.test_binascii",
    "test.test_binop",
    "test.test_bisect",
    "test.test_bool",
    "test.test_buffer",
    "test.test_bufio",
    "test.test_builtin",
    "test.test_bz2",
    "test.test_c_locale_coercion",
    "test.test_calendar",
    "test.test_cgi",
    "test.test_cgitb",
    "test.test_charmapcodec",
    "test.test_class",
    "test.test_cmath",
    "test.test_cmd",
    "test.test_cmd_line",
    "test.test_cmd_line_script",
    "test.test_code",
    "test.test_code_module",
    "test.test_codeccallbacks",
    "test.test_codecencodings_cn",
    "test.test_codecencodings_hk",
    "test.test_codecencodings_iso2022",
    "test.test_codecencodings_jp",
    "test.test_codecencodings_kr",
    "test.test_codecencodings_tw",
    "test.test_codecs",
    "test.test_codeop",
    "test.test_collections",
    "test.test_colorsys",
    "test.test_crypt",
    "test.test_curses",
    "test.test_compare",
    "test.test_compileall",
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
    "test.test_context",
    "test.test_contextlib",
    "test.test_contextlib_async",
    "test.test_copy",
    "test.test_copyreg",
    "test.test_coroutines",
    "test.test_cprofile",
    "test.test_csv",
    "test.test_ctypes",
    "test.test_dataclasses",
    "test.test_datetime",
    "test.test_dbm",
    "test.test_dbm_dumb",
    "test.test_dbm_gnu",
    "test.test_dbm_ndbm",
    "test.test_decimal",
    "test.test_decorators",
    "test.test_defaultdict",
    "test.test_deque",
    "test.test_descr",
    "test.test_descrtut",
    "test.test_dict",
    "test.test_dictcomps",
    "test.test_dictviews",
    "test.test_difflib",
    "test.test_doctest",
    "test.test_docxmlrpc",
    "test.test_dynamic",
    "test.test_dynamicclassattribute",
    "test.test_email",
    "test.test_ensurepip",
    "test.test_enum",
    "test.test_enumerate",
    "test.test_eof",
    "test.test_eintr",
    "test.test_epoll",
    "test.test_errno",
    "test.test_except_star",
    "test.test_exception_group",
    "test.test_exception_hierarchy",
    "test.test_exception_variations",
    "test.test_exceptions",
    "test.test_extcall",
    "test.test_fcntl",
    "test.test_file",
    "test.test_file_eintr",
    "test.test_filecmp",
    "test.test_fileinput",
    "test.test_fileio",
    "test.test_finalization",
    "test.test_float",
    "test.test_flufl",
    "test.test_fnmatch",
    "test.test_fork1",
    "test.test_format",
    "test.test_fractions",
    "test.test_frame",
    "test.test_frozen",
    "test.test_fstring",
    "test.test_ftplib",
    "test.test_funcattrs",
    "test.test_functools",
    "test.test_future_stmt",
    "test.test_gc",
    "test.test_generator_stop",
    "test.test_generators",
    "test.test_genericalias",
    "test.test_genericclass",
    "test.test_genericpath",
    "test.test_genexps",
    "test.test_getopt",
    "test.test_getpass",
    "test.test_gettext",
    "test.test_glob",
    "test.test_global",
    "test.test_grammar",
    "test.test_graphlib",
    "test.test_grp",
    "test.test_gzip",
    "test.test_hash",
    "test.test_hashlib",
    "test.test_heapq",
    "test.test_hmac",
    "test.test_html",
    "test.test_htmlparser",
    "test.test_http_cookiejar",
    "test.test_http_cookies",
    "test.test_httplib",
    "test.test_httpservers",
    "test.test_imaplib",
    "test.test_imghdr",
    "test.test_importlib",
    "test.test_index",
    "test.test_inspect",
    "test.test_int",
    "test.test_int_literal",
    "test.test_interpreters",
    "test.test_io",
    "test.test_ioctl",
    "test.test_ipaddress",
    "test.test_isinstance",
    "test.test_iter",
    "test.test_iterlen",
    "test.test_itertools",
    "test.test_json",
    "test.test_keyword",
    "test.test_keywordonlyarg",
    "test.test_largefile",
    "test.test_lib2to3.test_all_fixers",
    "test.test_lib2to3.test_fixers",
    "test.test_lib2to3.test_main",
    "test.test_lib2to3.test_parser",
    "test.test_lib2to3.test_pytree",
    "test.test_lib2to3.test_refactor",
    "test.test_lib2to3.test_util",
    "test.test_linecache",
    "test.test_list",
    "test.test_listcomps",
    "test.test__locale",
    "test.test_locale",
    "test.test_logging",
    "test.test_long",
    "test.test_longexp",
    "test.test_lzma",
    "test.test_mailbox",
    "test.test_mailcap",
    "test.test_marshal",
    "test.test_math",
    "test.test_memoryio",
    "test.test_memoryview",
    "test.test_metaclass",
    "test.test_mimetypes",
    "test.test_minidom",
    "test.test_mmap",
    "test.test_module",
    "test.test_modulefinder",
    "test.test_monitoring",
    "test.test_multibytecodec",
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
    "test.test_named_expressions",
    "test.test_netrc",
    "test.test_nntplib",
    "test.test_ntpath",
    "test.test_numeric_tower",
    "test.test_opcache",
    "test.test_opcodes",
    "test.test_openpty",
    "test.test_operator",
    "test.test_optparse",
    "test.test_ordered_dict",
    "test.test_os",
    "test.test_pathlib",
    "test.test_patma",
    "test.test_pdb",
    "test.test_pep646_syntax",
    "test.test_pickle",
    "test.test_picklebuffer",
    "test.test_pickletools",
    "test.test_pipes",
    "test.test_pkg",
    "test.test_pkgutil",
    "test.test_platform",
    "test.test_plistlib",
    "test.test_poll",
    "test.test_popen",
    "test.test_poplib",
    "test.test_positional_only_arg",
    "test.test_posix",
    "test.test_posixpath",
    "test.test_pow",
    "test.test_pprint",
    "test.test_print",
    "test.test_profile",
    "test.test_property",
    "test.test_pstats",
    "test.test_pty",
    "test.test_pulldom",
    "test.test_pwd",
    "test.test_py_compile",
    "test.test_pyclbr",
    "test.test_pydoc",
    "test.test_pyexpat",
    "test.test_queue",
    "test.test_quopri",
    "test.test_raise",
    "test.test_random",
    "test.test_range",
    "test.test_re",
    "test.test_readline",
    "test.test_repl",
    "test.test_reprlib",
    "test.test_resource",
    "test.test_richcmp",
    "test.test_rlcompleter",
    "test.test_robotparser",
    "test.test_runpy",
    "test.test_sax",
    "test.test_sched",
    "test.test_scope",
    "test.test_script_helper",
    "test.test_secrets",
    "test.test_select",
    "test.test_selectors",
    "test.test_set",
    "test.test_setcomps",
    "test.test_shelve",
    "test.test_shlex",
    "test.test_shutil",
    "test.test_signal",
    "test.test_site",
    "test.test_slice",
    "test.test_smtplib",
    "test.test_sndhdr",
    "test.test_socket",
    "test.test_socketserver",
    "test.test_sort",
    "test.test_source_encoding",
    "test.test_spwd",
    "test.test_sqlite3",
    "test.test_ssl",
    "test.test_stat",
    "test.test_statistics",
    "test.test_strftime",
    "test.test_string",
    "test.test_string_literals",
    "test.test_stringprep",
    "test.test_strptime",
    "test.test_strtod",
    "test.test_struct",
    "test.test_structseq",
    "test.test_syntax",
    "test.test_subclassinit",
    "test.test_subprocess",
    "test.test_sunau",
    "test.test_sundry",
    "test.test_super",
    "test.test_support",
    "test.test_symtable",
    "test.test_sys",
    "test.test_sys_setprofile",
    "test.test_syslog",
    "test.test_sys_settrace",
    "test.test_tabnanny",
    "test.test_tarfile",
    "test.test_telnetlib",
    "test.test_tempfile",
    "test.test_termios",
    "test.test_textwrap",
    "test.test_tokenize",
    "test.test_thread",
    "test.test_threadedtempfile",
    "test.test_threading",
    "test.test_threading_local",
    "test.test_threadsignals",
    "test.test_time",
    "test.test_timeit",
    "test.test_tomllib",
    "test.test_trace",
    "test.test_traceback",
    "test.test_tracemalloc",
    "test.test_tty",
    "test.test_tuple",
    "test.test_type_aliases",
    "test.test_type_annotations",
    "test.test_type_comments",
    "test.test_type_params",
    "test.test_typechecks",
    "test.test_typing",
    "test.test_ucn",
    "test.test_unary",
    "test.test_unicode",
    "test.test_unicode_file",
    "test.test_unicode_file_functions",
    "test.test_unicode_identifiers",
    "test.test_unicodedata",
    "test.test_unittest",
    "test.test_univnewlines",
    "test.test_unpack",
    "test.test_unpack_ex",
    "test.test_unparse",
    "test.test_urllib",
    "test.test_urllib2",
    "test.test_urllib2_localnet",
    "test.test_urllib_response",
    "test.test_urlparse",
    "test.test_userdict",
    "test.test_userlist",
    "test.test_userstring",
    "test.test_utf8_mode",
    "test.test_utf8source",
    "test.test_uu",
    "test.test_uuid",
    "test.test_venv",
    "test.test_wait3",
    "test.test_wait4",
    "test.test_warnings",
    "test.test_wave",
    "test.test_weakref",
    "test.test_weakset",
    "test.test_webbrowser",
    "test.test_with",
    "test.test_wsgiref",
    "test.test_xdrlib",
    "test.test_xml_dom_minicompat",
    "test.test_xml_dom_xmlbuilder",
    "test.test_xml_etree",
    "test.test_xml_etree_c",
    "test.test_xmlrpc",
    "test.test_yield_from",
    "test.test_zipapp",
    "test.test_zipfile",
    "test.test_zipimport",
    "test.test_zipimport_support",
    "test.test_zlib",
    "test.test_zoneinfo",
]

# Opt-in local-only suites that require live internet access (never run in CI).
LOCAL_NETWORK_SUITES = [
    "test.test_codecmaps_cn",
    "test.test_codecmaps_hk",
    "test.test_codecmaps_jp",
    "test.test_codecmaps_kr",
    "test.test_codecmaps_tw",
    "test.test_smtpnet",
    "test.test_timeout",
    "test.test_urllib2net",
    "test.test_urllibnet",
    "test.test_xmlrpc_net",
]

# Opt-in local-only multi-GB RAM / sparse disk suites (re-run with
# `-u largefile,extralargefile` resources; never run with those flags in CI).
# Note: test_bigmem and test_largefile also run their fast low-RAM subsets in
# DEFAULT_SUITES without those resources enabled.
LOCAL_BIGMEM_SUITES = [
    "test.test_bigaddrspace",
    "test.test_bigmem",
    "test.test_largefile",
    "test.test_zipfile64",
]

# Audited individual test methods that need `_testcapi`, which bpython
# lacks until it has a C API. Skipped transparently in the runner (never
# modifying `stdlib/` and never shipping fake C-API modules in `bpython`) so
# the remaining pure-Python tests in these suites stay regression-gated.
CAPI_SKIP_TESTS: dict[str, list[str]] = {
    "test.test_audit": [
        "test.test_audit.AuditTest.test_unraisablehook",
    ],
    "test.test_cmd_line": [
        "test.test_cmd_line.CmdLineTest.test_pythonmalloc",
    ],
    "test.test_exceptions": [
        "test.test_exceptions.ExceptionTests.test_memory_error_in_subinterp",
    ],
    "test.test_int": [
        "test.test_int.IntStrDigitLimitsTests.test_int_max_str_digits_is_per_interpreter",
        "test.test_int.IntSubclassStrDigitLimitsTests.test_int_max_str_digits_is_per_interpreter",
    ],
    "test.test_os": [
        "test.test_os.ForkTests.test_fork_warns_when_non_python_thread_exists",
    ],
    "test.test_socket": [
        "test.test_socket.GeneralModuleTests.test_getaddrinfo_int_port_overflow",
    ],
    "test.test_sys": [
        "test.test_sys.SysModuleTest.test_getallocatedblocks",
    ],
    "test.test_syslog": [
        "test.test_syslog.Test.test_subinterpreter_closelog",
        "test.test_syslog.Test.test_subinterpreter_openlog",
        "test.test_syslog.Test.test_subinterpreter_syslog",
    ],
    "test.test_threading": [
        "test.test_threading.SubinterpThreadingTests.test_threads_join",
        "test.test_threading.SubinterpThreadingTests.test_threads_join_2",
    ],
}

# Tests that depend on the GIL to order two threads: CPython fails them too if
# the other thread is delayed. They pass most of the time here.
RACY_TESTS = {
    # Ten threads run `call_count += 1` of the same Mock.
    "test.test_asyncio.test_threads.ToThreadTests.test_to_thread_concurrent",
    # The result wakes the caller before the pool counts the worker as idle.
    "test.test_concurrent_futures.test_process_pool."
    "ProcessPoolSpawnProcessPoolExecutorTest.test_idle_process_reuse_one",
    "test.test_concurrent_futures.test_process_pool."
    "ProcessPoolForkserverProcessPoolExecutorTest.test_idle_process_reuse_one",
    # The server's cleanup closes the socket that the client still uses.
    "test.test_socket.NetworkConnectionAttributesTest.testSourceAddress",
    # It looks at a thread that may not have raised its exception yet.
    "test.test_sys.SysModuleTest.test_current_exceptions",
}

# CPython's own extension modules for its test suite, which bpython loads as
# they were compiled, and where Debian's libpython3.12-testsuite has them.
TEST_EXTENSIONS = ["_ctypes_test", "_testmultiphase", "_testsinglephase"]
EXTENSION_DIR = Path("/usr/lib/python3.12/lib-dynload")

# Extra test.support resources required by individual suites, on top of
# the global resources selected by --network / --bigmem.
SUITE_RESOURCES = {
    "test.test_decimal": ["decimal"],
    "test.test_eintr": ["walltime"],
    "test.test_socketserver": ["network"],
    "test.test_curses": ["curses"],
}

RAN_RE = re.compile(r"^Ran\s+(\d+)\s+tests?\s+in\s+([0-9.]+)s", re.MULTILINE)
FAIL_RE = re.compile(r"(?<!expected )failures=(\d+)")
ERR_RE = re.compile(r"errors=(\d+)")
SKIP_RE = re.compile(r"skipped=(\d+)")
# "FAIL: test_x (test.test_mod.Class.test_x) [subtest]"
FAILED_ID_RE = re.compile(
    r"^(?:FAIL|ERROR): [^(\n]*\(([^()\s]+)\)", re.MULTILINE)


def normalize_name(name: str) -> str:
    if name.startswith("test."):
        return name
    return f"test.{name}"


def failed_ids(mod: str, returncode: int, out: str) -> list[str]:
    """The tests that failed, or the suite itself if it names none."""
    if returncode == 0:
        return []
    ids = {i.removeprefix("unittest.loader._FailedTest.")
           for i in FAILED_ID_RE.findall(out)}
    return sorted(ids) or [mod]


def remove_grammar_caches() -> None:
    """Deletes what lib2to3 caches in the source tree."""
    for path in (ROOT / "stdlib" / "lib2to3").glob("*Grammar3*.pickle"):
        path.unlink()


def read_known_failures() -> set[str]:
    return set(KNOWN_FAILURES.read_text(encoding="utf-8").split())


def report_failures(results: list[dict], known: set[str]) -> int:
    """Prints how the failures differ from the known ones. Returns the exit
    status."""
    failed = {i for r in results for i in r["failed"]}
    racy = sorted(failed & RACY_TESTS)
    if racy:
        print("lost a race that the GIL hides:", *racy, sep="\n  ")
    failed -= RACY_TESTS
    # A suite that crashed says nothing about its tests.
    suites = tuple(r["mod"] + "." for r in results if r["ran"] > 0)
    in_run = {k for k in known if (k + ".").startswith(suites)}
    fixed = sorted(in_run - failed)
    if fixed:
        print("known to fail but did not:", *fixed, sep="\n  ")
    new = sorted(failed - known)
    if new:
        print("NEW FAILURES:", *new, sep="\n  ")
    print(f"{len(new)} new failure(s), {len(failed) - len(new)} known")
    return 1 if new else 0


def link_extensions(target: Path) -> None:
    """Links the test extensions into `target`, away from the other modules
    of the system's Python."""
    target.mkdir()
    for name in TEST_EXTENSIONS:
        for path in EXTENSION_DIR.glob(f"{name}.*.so"):
            (target / path.name).symlink_to(path)


def build_sqlite_limits(target: Path) -> None:
    """Expose C integer bounds only to the upstream sqlite3 tests."""
    headers = sysconfig.get_paths()
    subprocess.run([
        "cc", "-std=c11", "-shared", "-fPIC",
        "-I" + headers["include"], "-I" + headers["platinclude"],
        str(ROOT / "tests/capi/limits.c"),
        "-o", str(target / "_testcapi.so"),
    ], check=True)


def kill_group(proc):
    """Kills a test process and all that it started."""
    with contextlib.suppress(ProcessLookupError):
        os.killpg(proc.pid, signal.SIGKILL)


def run_one(bpython: Path, mod: str, timeout: int, resources: list[str] | None = None) -> dict:
    env = os.environ.copy()
    if mod == "test.test_curses":
        env["TERM"] = "xterm-256color"
    res_list = resources if resources is not None else ["cpu"]
    for extra in SUITE_RESOURCES.get(mod, []):
        if extra not in res_list:
            res_list = res_list + [extra]
    skip_ids = CAPI_SKIP_TESTS.get(mod, [])
    # Each child is a session leader. Give ioctl its own controlling
    # terminal and keep both ends open until the child exits.
    terminal = ""
    if mod == "test.test_ioctl":
        terminal = (
            "import fcntl, os, termios\n"
            "_master, _slave = os.openpty()\n"
            "fcntl.ioctl(_slave, termios.TIOCSCTTY, 0)\n"
        )
    runner = (
        "import sys, test.support as _s, unittest\n"
        f"{terminal}"
        f"_s.use_resources = {res_list!r}\n"
        "_s.has_no_debug_ranges = lambda: False\n"
        f"_skip_ids = set({skip_ids!r})\n"
        "if _skip_ids:\n"
        "    _orig_load = unittest.TestLoader.loadTestsFromName\n"
        "    def _mark(suite):\n"
        "        for t in suite:\n"
        "            if isinstance(t, unittest.TestSuite):\n"
        "                _mark(t)\n"
        "            elif t.id() in _skip_ids:\n"
        "                setattr(t, t._testMethodName, unittest.skip('requires _testcapi')(getattr(t, t._testMethodName)))\n"
        "    def _patched_load(self, name, module=None):\n"
        "        s = _orig_load(self, name, module)\n"
        "        _mark(s)\n"
        "        return s\n"
        "    unittest.TestLoader.loadTestsFromName = _patched_load\n"
        "unittest.main(module=None, argv=['unittest', sys.argv[1]])\n"
    )
    t0 = time.monotonic()
    with tempfile.TemporaryDirectory(
        prefix="bpython-test-", ignore_cleanup_errors=True
    ) as workdir, tempfile.TemporaryDirectory(
        prefix="bpython-ext-"
    ) as extdir:
        extensions = Path(extdir) / "modules"
        link_extensions(extensions)
        if mod == "test.test_sqlite3" or mod.startswith("test.test_sqlite3."):
            build_sqlite_limits(extensions)
        env["PYTHONPATH"] = f"{ROOT / 'stdlib'}{os.pathsep}{extensions}"
        with subprocess.Popen(
            [str(bpython), "-B", "-c", runner, mod],
            cwd=workdir,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        ) as proc:
            try:
                stdout, stderr = proc.communicate(timeout=timeout)
            except subprocess.TimeoutExpired:
                kill_group(proc)
                try:
                    proc.communicate(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    for stream in (proc.stdout, proc.stderr):
                        if stream is not None:
                            stream.close()
                    proc.wait()
                return {
                    "mod": mod,
                    "status": "TIMEOUT",
                    "ran": 0,
                    "passed": 0,
                    "skipped": 0,
                    "failures": 0,
                    "errors": 0,
                    "elapsed": float(timeout),
                    "failed": [mod],
                    "note": f"timed out after {timeout}s",
                }
            except BaseException:
                kill_group(proc)
                proc.kill()
                proc.wait()
                raise
            returncode = proc.returncode
        elapsed = time.monotonic() - t0
        out = (stdout or "") + "\n" + (stderr or "")
        matches = list(RAN_RE.finditer(out))
        if not matches:
            tail = [ln for ln in out.strip().splitlines() if ln.strip()][-3:]
            return {
                "mod": mod,
                "status": f"CRASH({returncode})",
                "ran": 0,
                "passed": 0,
                "skipped": 0,
                "failures": 0,
                "errors": 0,
                "elapsed": elapsed,
                "failed": [mod],
                "note": " | ".join(tail)[:140],
            }
        # First summary: suites like test_eintr run an inner unittest in a
        # subprocess and then print an outer "Ran 1 test" wrapper summary.
        # Use the first summary's ran count, but merge failures/errors/
        # skips across all summaries so an outer wrapper failure counts.
        ran = int(matches[0].group(1))
        fails = errs = skips = 0
        for i, m in enumerate(matches):
            end = matches[i + 1].start() if i + 1 < len(matches) else len(out)
            tail_block = out[m.end():end]
            fails = max(fails, int(FAIL_RE.search(tail_block).group(1)) if FAIL_RE.search(tail_block) else 0)
            errs = max(errs, int(ERR_RE.search(tail_block).group(1)) if ERR_RE.search(tail_block) else 0)
            skips = max(skips, int(SKIP_RE.search(tail_block).group(1)) if SKIP_RE.search(tail_block) else 0)
        passed = max(0, ran - fails - errs - skips)
        status = "OK" if returncode == 0 else "FAIL"
        return {
            "mod": mod,
            "status": status,
            "ran": ran,
            "passed": passed,
            "skipped": skips,
            "failures": fails,
            "errors": errs,
            "elapsed": elapsed,
            "failed": failed_ids(mod, returncode, out),
            "note": "",
        }


def coverage_suites() -> tuple[list[str], int]:
    """Use the vendored regrtest inventory, including platform-only tests."""
    output = subprocess.check_output(
        [sys.executable, "-B", "-S", "-m", "test", "--list-tests"],
        cwd=ROOT,
        env={**os.environ, "PYTHONPATH": str(ROOT / "stdlib")},
        text=True,
    )
    inventory = {normalize_name(name) for name in output.splitlines()}
    # regrtest splits packages such as test_future_stmt, but runs the
    # seven test_lib2to3 children in a single package invocation.
    selected = set(DEFAULT_SUITES)
    if any(name.startswith("test.test_lib2to3.") for name in selected):
        selected.add("test.test_lib2to3")
    suites = sorted(
        name for name in inventory
        if name in selected or name.rpartition(".")[0] in selected
    )
    if not suites:
        raise RuntimeError("no offline tests in the regrtest inventory")
    return suites, len(inventory)


def coverage_counts(rows, total):
    """Count modules before applying the known-failure and race filters."""
    clean = partial = empty = failed = 0
    # unittest counts skipped subtests individually. Their count can
    # exceed testsRun even when some methods passed.
    for row in rows:
        if row["status"] != "OK":
            failed += 1
        elif not row["ran"]:
            empty += 1
        elif row["skipped"]:
            partial += 1
        else:
            clean += 1
    return clean, partial, empty, failed, total - len(rows)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("modules", nargs="*", help="CPython test modules (default: curated offline suite)")
    ap.add_argument("--bpython", type=Path, default=DEFAULT_BPYTHON)
    ap.add_argument("--timeout", type=int, default=90)
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--markdown", action="store_true", help="Print a Markdown summary table")
    ap.add_argument(
        "--coverage", action="store_true",
        help="Measure offline coverage against regrtest --list-tests",
    )
    ap.add_argument("--network", action="store_true", help="Run opt-in local live-network suites")
    ap.add_argument("--bigmem", action="store_true", help="Run opt-in local largefile/bigmem suites")
    ap.add_argument("--update", action="store_true",
                    help="Rewrite the list of known failures from this run")
    args = ap.parse_args()
    if args.coverage and (
        args.modules or args.network or args.bigmem or args.update
    ):
        ap.error("--coverage requires the default offline selection")
    if args.update and (args.modules or args.network or args.bigmem):
        ap.error("--update needs a run of the default suites")
    bp_str = str(args.bpython)
    if os.sep in bp_str or (os.altsep and os.altsep in bp_str) or args.bpython.exists():
        args.bpython = args.bpython.resolve()
    else:
        found = shutil.which(bp_str)
        if found:
            args.bpython = Path(found).resolve()

    resources = ["cpu"]
    if args.network:
        resources.extend(["network", "urlfetch"])
    if args.bigmem:
        resources.extend(["largefile", "extralargefile"])

    total = None
    if args.coverage:
        suites, total = coverage_suites()
    elif args.modules:
        suites = [normalize_name(m) for m in args.modules]
    elif args.network or args.bigmem:
        suites = []
        if args.network:
            suites.extend(LOCAL_NETWORK_SUITES)
        if args.bigmem:
            suites.extend(LOCAL_BIGMEM_SUITES)
    else:
        suites = DEFAULT_SUITES
    results: dict[str, dict] = {}
    with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as ex:
        futs = {ex.submit(run_one, args.bpython, m, args.timeout, resources): m for m in suites}
        for f in as_completed(futs):
            r = f.result()
            results[r["mod"]] = r
    remove_grammar_caches()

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
    if total is not None:
        clean, partial, empty, failed_count, missing = coverage_counts(
            ordered, total
        )
        print(
            f"\nCPython modules: {clean}/{total} passed without skips, "
            f"{partial} OK with skips, {empty} ran no tests, "
            f"{failed_count} failed, {missing} unselected"
        )
    if args.update:
        failed = {i for r in ordered for i in r["failed"]} - RACY_TESTS
        KNOWN_FAILURES.write_text("".join(f"{i}\n" for i in sorted(failed)),
                                  encoding="utf-8")
    return report_failures(ordered, read_known_failures())


if __name__ == "__main__":
    raise SystemExit(main())
