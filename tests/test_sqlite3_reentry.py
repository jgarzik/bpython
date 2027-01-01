"""Converters cannot replace the statement being read by their cursor."""
import sqlite3

con = sqlite3.connect(":memory:", detect_types=sqlite3.PARSE_COLNAMES)
cur = con.cursor()
try:
    for operation in (cur.close, lambda: cur.__init__(con), cur.fetchone,
                      lambda: cur.execute("select 3")):
        sqlite3.register_converter("REENTER", lambda data: operation())
        cur.execute('select 1 as "x [REENTER]", 2')
        try:
            cur.fetchall()
        except sqlite3.ProgrammingError as exc:
            print(str(exc))
        else:
            raise AssertionError("recursive cursor use succeeded")
        assert cur.execute("select 42").fetchone() == (42,)
finally:
    sqlite3.converters.pop("REENTER", None)
    cur.close()
    con.close()

# Row factories run after the current row has been consumed.
con = sqlite3.connect(":memory:")
try:
    cur = con.cursor()
    cur.row_factory = lambda cursor, row: (cursor.close(), row)[1]
    assert cur.execute("select 7").fetchone() == (7,)
finally:
    con.close()
