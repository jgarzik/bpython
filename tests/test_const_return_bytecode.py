"""Returns of constants compile to RETURN_CONST, and a NOP stays only where
it is the sole instruction of its line."""
SOURCES = (
    "lambda: None", "lambda: 1", "lambda: ()", "lambda x: x", "lambda c: c or 1",
    "def f(): pass", "def f(): return", "def f(): return 1", "def f():\n 'doc'",
    "def f():\n pass\n pass", "def f():\n return (\n  1)",
    "def f(x):\n if x: return 1\n return 2",
    "class C: pass", "class C:\n pass\n x = 1",
)
for source in SOURCES:
    mode = "eval" if source.startswith("lambda") else "exec"
    outer = compile(source, "f", mode)
    code = next(c for c in outer.co_consts if hasattr(c, "co_code"))
    print(repr(source), code.co_code.hex(), code.co_consts, list(code.co_lines()))
