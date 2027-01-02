"""Transactions and statement boundaries as observed by Python callbacks."""

import sqlite3
import warnings

db = sqlite3.connect(":memory:")
log = []
db.set_trace_callback(log.append)
db.execute("create table t(x)")
db.execute("insert into t values (1)")
db.executescript("select * from t")
db.autocommit = False
db.close()
print(log)

db = sqlite3.connect(":memory:")
db.execute("create table t(x)")
db.execute("insert into t values(1); /* trailing */ -- note")
print(db.execute("update t set x=2 returning x").fetchall())
db.commit()
print(db.execute("vacuum").rowcount)
with warnings.catch_warnings(record=True) as events:
    warnings.simplefilter("always")
    print(db.execute("select :a", (42,)).fetchone())
    print([e.category.__name__ for e in events])


class Params:
    def __len__(self):
        return 1

    def __getitem__(self, index):
        assert index == 0
        return "arg"


print(db.execute("select ?", Params()).fetchone())


class Adapter:
    def __conform__(self, protocol):
        parameters.clear()
        return 42


parameters = [Adapter(), 2]
try:
    db.execute("select ?, ?", parameters)
except IndexError:
    print("parameters changed")
db.close()
