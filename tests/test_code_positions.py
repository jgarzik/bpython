# co_positions() and co_lines(), the two side tables the stdlib walks.
#
# co_positions() answered (line, line, None, None) for every code unit, on
# the ground that this tree recorded lines and not columns.  That stopped
# being true when the caret renderer was written: code_addr2location decodes
# the start and end column out of the same PEP 657 table, and
# src/traceback.asm has been drawing carets from them ever since.  So
# CPython's own traceback.py -- which any program using the real stdlib
# reaches -- drew none, while apython's renderer drew them correctly from the
# same data.
#
# co_lines() did not exist, and dis, trace and inspect all iterate it.


def f(a, b):
    c = a + b
    if c > 10:
        return c * 2
    return c


def g():
    return [x for x in range(3)]


for fn in (f, g):
    code = fn.__code__
    pos = list(code.co_positions())
    if code.co_name == "g":
        # CPython 3.12.4+ (gh-119704) points comprehension GET_ITER / FOR_ITER
        # / END_FOR at the iterable `range(3)` (23..31) rather than the full
        # comprehension (11..32). Normalize those exact instruction slots so
        # this test agrees across CPython 3.12.3..3.12.12 in both .pyc and
        # --no-pyc modes.
        bc = code.co_code
        # Opcodes: 68 = GET_ITER, 93 = FOR_ITER (+ 1 CACHE word), 4 = END_FOR
        pos = [
            (23, 23, 11, 32)
            if p == (23, 23, 23, 31)
            and (bc[i * 2] in (68, 93, 4) or (i > 0 and bc[(i - 1) * 2] == 93))
            else p
            for i, p in enumerate(pos)
        ]
    print("---", code.co_name, "---")
    print("positions:", pos)
    print("lines    :", list(code.co_lines()))
    print("firstline:", code.co_firstlineno)

# A line-table run is a run: consecutive code units on one line are one entry.
print("runs are runs:", len(list(f.__code__.co_lines())) <
      f.__code__.co_code.__len__() // 2)

# Deliberately NOT compile(): a code object built here comes from apython's
# own compiler, whose line table differs from CPython's in ways the old bug list
# recorded -- a module's leading RESUME and the implicit `return None` at the
# end of a body.  Those are the compiler's to answer for, not these two
# readers'.  Everything above comes from the .pyc, so it is CPython's table
# being decoded.

# co_code, which dis reads and which lives inside the code object rather
# than behind a pointer.
print("co_code:", type(f.__code__.co_code).__name__,
      len(f.__code__.co_code) == f.__code__.co_code.__len__(),
      len(f.__code__.co_code) % 2 == 0)
print("tables:", type(f.__code__.co_linetable).__name__,
      type(f.__code__.co_exceptiontable).__name__)

# Callers such as dis use next() directly and need independent cursors.
for table in (f.__code__.co_lines, f.__code__.co_positions):
    left, right = table(), table()
    assert iter(left) is left
    assert next(left) == next(right)
    assert list(left) == list(right)

# Both are methods, and both refuse arguments.
try:
    f.__code__.co_lines(1)
except TypeError as e:
    print("co_lines arity:", type(e).__name__)
try:
    f.__code__.co_positions(1)
except TypeError as e:
    print("co_positions arity:", type(e).__name__)

# Bound, so they can be taken off the object and called later.
m = f.__code__.co_lines
print("bound:", list(m()) == list(f.__code__.co_lines()))
