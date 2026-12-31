"""_crypt and spwd: what they return, refuse and say about themselves."""
import warnings

with warnings.catch_warnings(record=True) as caught:
    warnings.simplefilter("always")
    import spwd
print([(w.category.__name__, str(w.message)) for w in caught])
warnings.simplefilter("ignore")
import _crypt
import crypt


def t(f, *args, **kwargs):
    try:
        r = repr(f(*args, **kwargs))
    except Exception as e:
        r = f"{type(e).__name__}: {e}"
    print(r)


print("-- crypt")
for args in ((), ("a",), ("a", 1), (1, "ab"), (None, "ab"), ("a", "ab", 3),
             ("a\0", "ab"), ("a", "ab\0"), ("a", ""), ("a", "*0"), ("", "ab"),
             ("\xe9", "ab"), ("\ud800", "ab"), ("a", "!!"), ("a" * 5000, "ab"),
             ("a", "$1$salt"), ("a", "$5$rounds=1000$salt"), ("a", "$6$salt")):
    t(_crypt.crypt, *args)
t(_crypt.crypt, "a", salt="b")
print(crypt.methods)
print([crypt.crypt("pw", crypt.crypt("pw", m)) == crypt.crypt("pw", crypt.crypt("pw", m))
       for m in crypt.methods])

print("-- spwd")
for args in ((), (1,), (None,), ("no_such_user",), ("r\0",), ("\udcff",), ("a", "b")):
    t(spwd.getspnam, *args)
t(spwd.getspnam, "root")
t(spwd.getspall)
t(spwd.getspall, 1)
kind = spwd.struct_spwd
print(kind, kind.n_fields, kind.n_sequence_fields, kind.n_unnamed_fields,
      kind.__match_args__, kind.__module__)
entry = kind(range(9))
print(entry, entry.sp_nam, entry.sp_pwd, len(entry), entry[8])
print(kind(range(11)).sp_nam, kind(range(11)))

print("-- documentation")
for module in (_crypt, spwd):
    print(module.__name__, repr(module.__doc__))
    for name, f in sorted(vars(module).items()):
        if not name.startswith("_"):
            print(name, getattr(f, "__text_signature__", None), repr(f.__doc__))
