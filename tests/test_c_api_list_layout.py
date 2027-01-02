"""The PyListObject item vector is visible to native sequence macros."""
import ctypes as c

ptr = c.c_void_p
obj = c.py_object
check = c.pythonapi.PyObject_Type
check.argtypes = obj,
check.restype = obj
append = c.pythonapi.PyList_Append
append.argtypes = obj, obj
append.restype = c.c_int


def show(values):
    assert check(values) is list
    count = c.c_ssize_t.from_address(id(values) + 16).value
    print(count == len(values))
    address = ptr.from_address(id(values) + 24).value
    if address:
        items = (obj * count).from_address(address)
        print([items[i] is v if v is values else items[i] == v
               for i, v in enumerate(values)])


data = [object(), 2.5, (1, 2), 9001]
data.append(data)
show(data)
data[1] = "new"
append(data, None)
show(data)
data.clear()
show(data)

# PyList_SET_ITEM fills NULL entries without a call back to Python.
new = c.pythonapi.PyList_New
new.argtypes = c.c_ssize_t,
new.restype = ptr
keep = c.pythonapi.Py_IncRef
keep.argtypes = obj,
keep.restype = None
drop = c.pythonapi.Py_DecRef
drop.argtypes = ptr,
drop.restype = None
convert = c.pythonapi.PyList_AsTuple
convert.argtypes = ptr,
convert.restype = obj
address = new(2)
items = (ptr * 2).from_address(ptr.from_address(address + 24).value)
for i, value in enumerate(("first", "second")):
    keep(value)
    items[i] = id(value)
print(convert(address))
drop(address)

get = c.pythonapi.PyList_GetItem
get.argtypes = obj, c.c_ssize_t
get.restype = ptr
put = c.pythonapi.PySequence_SetItem
put.argtypes = obj, c.c_ssize_t, obj
put.restype = c.c_int
data = [object()]
print(get(data, 0) == id(data[0]))
print(put(data, -1, "changed"), data)
for target in ((), {}, data):
    try:
        put(target, 10, object())
    except Exception as exc:
        print(type(exc).__name__)
