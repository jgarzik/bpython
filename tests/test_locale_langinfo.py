"""_locale: langinfo constants and values, and the gettext family."""
import _locale
import locale
import os
import struct
import tempfile
import threading


def t(f, *args, **kwargs):
    try:
        r = ascii(f(*args, **kwargs))
    except Exception as e:
        r = f"{type(e).__name__}: {e}"
    print(f.__name__, r)


def catalog(messages):
    """A GNU .mo file for a dict of messages."""
    ids = sorted(k.encode() for k in messages)
    texts = [messages[k.decode()].encode() for k in ids]
    n, at = len(ids), 28 + 16 * len(ids)
    tables, data = [], b""
    for strings in (ids, texts):
        for s in strings:
            tables.append(struct.pack("<II", len(s), at + len(data)))
            data += s + b"\0"
    header = struct.pack("<7I", 0x950412DE, 0, n, 28, 28 + 8 * n, 0, 0)
    return header + b"".join(tables) + data


CONSTANTS = {k: v for k, v in vars(_locale).items()
             if k.isupper() and not k.startswith("LC_")}
print(sorted(CONSTANTS.items()))
print(sorted(k for k in vars(locale) if k.isupper()))
for name in ("C", "C.UTF-8", "en_US.UTF-8"):
    try:
        print(locale.setlocale(locale.LC_ALL, name))
    except locale.Error as e:
        print(name, e)
        continue
    print([(k, _locale.nl_langinfo(v)) for k, v in sorted(CONSTANTS.items())
           if k != "CHAR_MAX"])
for args in ((), ("a",), (99,), (-1,), (1 << 40,), (_locale.CODESET, 1)):
    t(_locale.nl_langinfo, *args)
t(_locale.nl_langinfo, key=1)

print("-- messages")
LONG = "long " * 900
with tempfile.TemporaryDirectory() as root:
    path = os.path.join(root, "en_US", "LC_MESSAGES")
    os.makedirs(path)
    with open(os.path.join(path, "bptest.mo"), "wb") as f:
        f.write(catalog({"": "Content-Type: text/plain; charset=UTF-8\n",
                         "hello": "gr\xfc\xdfe \u20ac", "big": LONG}))
    print(_locale.bindtextdomain("bptest", root) == root)
    print(_locale.bindtextdomain("bptest", None) == root)
    print(_locale.bindtextdomain("bptest", root.encode()) == root)
    t(_locale.dgettext, "bptest", "hello")
    print(_locale.dgettext("bptest", "big") == LONG)
    t(_locale.dcgettext, "bptest", "hello", _locale.LC_MESSAGES)
    t(_locale.dcgettext, "bptest", "hello", _locale.LC_TIME)
    t(_locale.gettext, "hello")
    t(_locale.textdomain, "bptest")
    t(_locale.gettext, "hello")
    t(_locale.dgettext, None, "hello")
    t(_locale.gettext, "missing " * 500)

print("-- arguments")
for args in ((), (1,), ("a", "b"), ("a\0",), ("\ud800",), (None,)):
    t(_locale.gettext, *args)
for args in ((), (1, "x"), ("m", None), ("a\0", "b"), ("m", "b\0")):
    t(_locale.dgettext, *args)
for args in (("m", "x"), ("m", "x", "y"), (1, "x", 5), (None, "x", 5)):
    t(_locale.dcgettext, *args)
for args in ((), (1,), (None,), ("",), (None,), ("a\0",)):
    t(_locale.textdomain, *args)
for args in (("dom",), ("", None), ("dom", 1), (None, None), ("dom", "/tmp/x"),
             ("dom", "a\0"), ("dom", b"/tmp/y"), ("dom", None)):
    t(_locale.bindtextdomain, *args)
for args in (("dom",), ("dom", None), ("dom", "UTF-8"), ("dom", None), ("dom", 1),
             (None, "x")):
    t(_locale.bind_textdomain_codeset, *args)

print("-- threads")
# libintl frees a name when another call replaces it, so a result must be
# copied before any other thread can make such a call.
torn = []


def rebind(k):
    for i in range(5000):
        name = f"dom{k}_{i % 7}" + "x" * (i % 50)
        directory = "/nonexistent/" + name
        if _locale.textdomain(name) != name:
            torn.append(name)
        if _locale.bindtextdomain("shared", directory) != directory:
            torn.append(directory)
        if not _locale.bindtextdomain("shared", None).startswith("/nonexistent/dom"):
            torn.append("binding")


threads = [threading.Thread(target=rebind, args=(k,)) for k in range(6)]
for thread in threads:
    thread.start()
for thread in threads:
    thread.join()
print(torn[:3])

print("-- documentation")
for name, f in sorted(vars(_locale).items()):
    if callable(f) and not isinstance(f, type) and not name.startswith("__"):
        print(name, f.__text_signature__, repr(f.__doc__))
print(_locale.__doc__)
