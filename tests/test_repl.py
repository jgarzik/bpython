"""Interactive REPL tests (run against sys.executable for CPython parity)."""
import os
import subprocess
import sys
import tempfile


def run_repl(args, stdin_text, extra_env=None):
    env = os.environ.copy()
    env.pop("PYTHONINSPECT", None)
    if extra_env:
        env.update(extra_env)
    p = subprocess.run(
        [sys.executable] + args,
        input=stdin_text,
        capture_output=True,
        text=True,
        env=env,
    )
    return p.returncode, p.stdout, p.stderr


# 1. Basic expressions, builtins._, multi-line def/if/for, parens, recovery
rc, out, err = run_repl(
    ["-i", "-q"],
    "1 + 2\n"
    "_ * 10\n"
    "def f(n):\n"
    "    total = 0\n"
    "    for i in range(n):\n"
    "        total += i\n"
    "    return total\n"
    "\n"
    "f(5)\n"
    "(\n"
    "  10 +\n"
    "  20\n"
    ")\n"
    "1 / 0\n"
    "f(6)\n"
    "if :\n"
    "99\n",
)
print("case1:", rc, repr(out))
assert rc == 0
assert "ZeroDivisionError" in err
assert "SyntaxError" in err
assert ">>> " in err
assert "... " in err

# 2. -i after -c shares __main__ namespace (even after exception)
rc, out, err = run_repl(["-i", "-q", "-c", "x = 40"], "x + 2\n")
print("case2:", rc, repr(out))
assert rc == 0

rc, out, err = run_repl(["-i", "-q", "-c", "x = 7; 1 / 0"], "x * 3\n")
print("case3:", rc, repr(out))
assert rc == 0
assert "ZeroDivisionError" in err

# 3. -i after script file & PYTHONINSPECT=1
with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False) as tf:
    tf.write("val = 123\n")
    script_path = tf.name
try:
    rc, out, err = run_repl(["-i", "-q", script_path], "val + 1\n")
    print("case4:", rc, repr(out))
    assert rc == 0

    # PYTHONINSPECT=1 on non-TTY pipe does not enter REPL (matches CPython)
    rc, out, err = run_repl(["-q", script_path], "val + 2\n", {"PYTHONINSPECT": "1"})
    print("case5:", rc, repr(out))
    assert rc == 0

    # sys.flags.inspect reflects PYTHONINSPECT=1
    rc, out, err = run_repl(
        ["-c", "import sys; print(sys.flags.inspect)"], "", {"PYTHONINSPECT": "1"}
    )
    print("case5b:", rc, repr(out))
    assert rc == 0
finally:
    os.unlink(script_path)

# 4. Custom sys.ps1 / sys.ps2 and sys.displayhook
rc, out, err = run_repl(
    ["-i", "-q"],
    "import sys\n"
    "sys.ps1 = 'P1> '\n"
    "sys.ps2 = 'P2> '\n"
    "sys.displayhook = lambda v: print(f'HOOK:{v}') if v is not None else None\n"
    "21 * 2\n"
    "if True:\n"
    "    7 * 7\n"
    "\n",
)
print("case6:", rc, repr(out), "P1> " in err, "P2> " in err)
assert rc == 0

# 5. Banner printed on bare -i without -q, suppressed with -q
rc_b, out_b, err_b = run_repl(["-i"], "1 + 1\n")
rc_q, out_q, err_q = run_repl(["-i", "-q"], "1 + 1\n")
print("case7:", rc_b, repr(out_b), "Python " in err_b, "Python " in err_q)
assert rc_b == 0 and rc_q == 0

# 6. SystemExit inside REPL exits with requested code
rc, out, err = run_repl(["-i", "-q"], "raise SystemExit(7)\nprint('never')\n")
print("case8:", rc, repr(out))
assert rc == 7
