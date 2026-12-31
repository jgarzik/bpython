"""`_xxsubinterpreters`: life, scripts, shared data and limits."""

import os
import sys
import threading

import _xxsubinterpreters as interpreters


def report(exc):
    # 3.12.3 has a typing error in one message.
    print("  raised", type(exc).__name__, str(exc).replace("sunb", "sub"))


def run(interp, script, shared=None):
    """Runs a script and returns what it writes to the descriptor `out`."""
    r, w = os.pipe()
    names = dict(shared or {}, out=w)
    script = "import os\ndef say(*a): os.write(out, (' '.join(map(str, a))" \
             " + '\\n').encode())\n" + script
    try:
        interpreters.run_string(interp, script, names)
    except Exception as exc:
        report(exc)
    finally:
        os.close(w)
    with os.fdopen(r, encoding="utf-8") as f:
        text = f.read()
    print("".join("  " + line for line in text.splitlines(True)), end="")


def attempt(func, *args, **kwargs):
    try:
        print("  ->", repr(func(*args, **kwargs)))
    except Exception as exc:
        report(exc)


print("ids")
main = interpreters.get_main()
print(repr(main), str(main), int(main), hash(main) == hash(0), main == 0,
      main != 0, main == "0", interpreters.get_current() == main)
first = interpreters.create()
second = interpreters.create(isolated=False)
print(interpreters.list_all(), interpreters.is_running(main),
      interpreters.is_running(first))
for args, kwargs in [((), {}), ((0,), {}), ((-1,), {}), (("1",), {}),
                     ((99,), {}), ((99,), {"force": True}), ((1 << 70,), {}),
                     ((0, 1), {}), ((first,), {}), ((1.0,), {})]:
    attempt(interpreters.InterpreterID, *args, **kwargs)

print("state stays between scripts, apart from ours")
run(first, "x = 1; import sys; sys.marker = 5")
run(first, "say(x, sys.marker, __name__, sorted(globals()))")
run(second, "say('x' in globals())")
print(hasattr(sys, "marker"))

print("shared values")
values = dict(none=None, i=7, neg=-(1 << 63), text="é\ud800", raw=b"\0a")
run(first, "say(none, i, neg, ascii(text), raw)", values)
for bad in [1 << 63, 1.5, True, [], {1: 2}, "x", (), b"x", None]:
    print("  ", interpreters.is_shareable(bad), end="")
    attempt(interpreters.run_string, first, "", {"v": bad})
attempt(interpreters.run_string, first, "", {1: 2})
attempt(interpreters.run_string, first, "", {"a": 1 << 63})

print("errors")
for script in ["raise ValueError('a')", "raise SystemExit(3)", "x =",
               "import no_such_module", "raise KeyError('k')"]:
    attempt(interpreters.run_string, second, script)
attempt(interpreters.run_string, second, "a\0b")
attempt(interpreters.run_string, second, b"1")
attempt(interpreters.run_string, 99, "1")
attempt(interpreters.destroy, 99)
attempt(interpreters.destroy, main)
attempt(interpreters.run_string, main, "1")

print("limits")
for interp in first, second:
    for script in ["os.fork", "os.execv('/bin/true', ['true'])",
                   "import _thread; say(_thread.daemon_threads_allowed())",
                   "say(_thread._is_main_interpreter())",
                   "import signal; signal.signal(2, signal.SIG_IGN)",
                   "import syslog; syslog.openlog()",
                   "syslog.syslog('x')", "syslog.closelog()",
                   "import _imp; say("
                   "_imp._override_multi_interp_extensions_check(0))"]:
        if interp is second and "exec" in script:
            continue
        run(interp, script)
run(first, "os.fork()")
run(first, "import _lsprof")
run(first, "import subprocess, sys; "
           "say(subprocess.run(['true'], preexec_fn=print))")
run(first, "say(subprocess.run(['true']).returncode)")
import _imp
attempt(_imp._override_multi_interp_extensions_check, 1)

print("threads and environment")
run(first, "import threading\n"
           "t = threading.Thread(target=say, args=('from a thread',))\n"
           "t.start(); t.join()\n"
           "say(threading.current_thread() is threading.main_thread())")
os.environ["BP_SUBINTERP"] = "set later"
third = interpreters.create()
run(third, "say(os.environ.get('BP_SUBINTERP'))")
r, w = os.pipe()
r2, w2 = os.pipe()
t = threading.Thread(target=run, args=(third, "os.read(r, 1)"),
                     kwargs={"shared": {"r": r}})
u = threading.Thread(target=interpreters.run_string, args=(
    second, "import os; os.write(w, b'!'); os.read(r, 1)", {"r": r, "w": w2}))
u.start()
os.read(r2, 1)
print(interpreters.is_running(second))
attempt(interpreters.run_string, second, "1")
attempt(interpreters.destroy, second)
os.write(w, b"..")
t.start()
u.join()
t.join()
print(interpreters.is_running(second))

print("end")
interpreters.run_string(third, "import atexit, os\n"
                        "atexit.register(os.write, w, b'bye')", {"w": w2})
interpreters.destroy(third)
print(os.read(r2, 10))
attempt(interpreters.is_running, third)
print(interpreters.list_all())
del first, u
import gc
gc.collect()
print(interpreters.list_all())
fourth = interpreters.create()
print(repr(fourth))
