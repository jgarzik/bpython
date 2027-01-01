"""zip holds a reusable result tuple until the iterator is destroyed."""
import sys
import threading

items = [object() for _ in range(4)]
before = [sys.getrefcount(x) for x in items]
print([sys.getrefcount(x) - n for x, n in zip(items, before)])
z = zip(items)
first = next(z)
second = next(z)
del second
print([sys.getrefcount(x) - n for x, n in zip(items, before)])
del first, z
print([sys.getrefcount(x) for x in items] == before)


thread = threading.Thread(target=lambda: None)
thread.start()
thread.join()
z = zip(items)
next(z)
next(z)
print([sys.getrefcount(x) - n for x, n in zip(items, before)])
