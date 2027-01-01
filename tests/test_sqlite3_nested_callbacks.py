"""A SQL callback can use another cursor on the same connection."""

import sqlite3

db = sqlite3.connect(":memory:")
db.execute("create table log(value)")


def record(value):
    db.execute("insert into log values (?)", (value,))
    return value


def twice(value):
    row = db.execute("select record(?) + record(?)", (value, value))
    return row.fetchone()[0]


db.create_function("record", 1, record)
db.create_function("twice", 1, twice)
print(db.execute("select twice(3), twice(7)").fetchone())
print(db.execute("select * from log").fetchall())

# Preparation can also call Python before the statement exists.
authorizing = False


def authorize(*args):
    global authorizing
    if not authorizing:
        authorizing = True
        try:
            assert db.execute("select 3").fetchone() == (3,)
        finally:
            authorizing = False
    return sqlite3.SQLITE_OK


db.set_authorizer(authorize)
print(db.execute("select 4").fetchone())
db.close()

# A pending cursor retains the original native connection even if Python
# reinitializes the Connection object before consuming its remaining rows.
db = sqlite3.connect(":memory:")
seen = []


def add_one(value):
    seen.append(value)
    return value + 1


db.create_function("add_one", 1, add_one)
cursor = db.execute("select add_one(1) union all select add_one(2)")
db.__init__(":memory:")
print(cursor.fetchall(), seen)
db.close()
