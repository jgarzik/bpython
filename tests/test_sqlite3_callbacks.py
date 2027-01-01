"""SQLite callback failures report the original exception and callable."""
import sqlite3
import sys


def record(event):
    print(event.exc_type.__name__, event.object.__name__)


def divide():
    return 1 / 0


def huge():
    return 1 << 65


def trace(statement):
    raise LookupError(statement)


class Broken:
    def step(self, value):
        raise KeyError(value)

    def finalize(self):
        return None


old = sys.unraisablehook
db = sqlite3.connect(":memory:")
try:
    db.create_function("divide", 0, divide)
    db.create_function("huge", 0, huge)
    db.create_aggregate("broken", 1, Broken)
    sys.unraisablehook = record
    for enabled in (False, True):
        sqlite3.enable_callback_tracebacks(enabled)
        db.set_trace_callback(trace)
        print(db.execute("select 1").fetchone())
        db.set_trace_callback(None)
        for query in ("select divide()", "select huge()", "select broken(2)"):
            try:
                db.execute(query)
            except sqlite3.Error as exc:
                print(type(exc).__name__)
finally:
    sys.unraisablehook = old
    sqlite3.enable_callback_tracebacks(False)
    db.close()
