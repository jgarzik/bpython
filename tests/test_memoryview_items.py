"""Item access of memoryviews without dimensions, and format handling."""
import array

nan = memoryview(array.array("d", [float("nan")]))
print(nan == nan, nan != nan)
nan.release()
print(nan == nan, nan != nan, nan == memoryview(b""))
print(memoryview(b"ab").__eq__("ab"), memoryview(b"ab").__lt__(b"ab"))
print(hasattr(nan, "count"), hasattr(nan, "index"))

cell = memoryview(bytearray(4)).cast("i", ())
cell[()] = 7
print(cell[()], cell.tobytes(), cell[...] is cell)
cell[...] = 8
print(cell.tolist())
for key in (0, slice(None), (0,), "a"):
    for action in (cell.__getitem__, lambda k: cell.__setitem__(k, 1)):
        try:
            action(key)
        except Exception as exc:
            print(key, type(exc).__name__, exc)

target = memoryview(bytearray(4))
target[1:3] = memoryview(b"xy").cast("@B")
print(target.tobytes())
wide = memoryview(array.array("u", "ab"))
for read in (wide.tolist, lambda: wide[0], lambda: next(iter(wide))):
    try:
        print(read())
    except Exception as exc:
        print(type(exc).__name__, exc)
