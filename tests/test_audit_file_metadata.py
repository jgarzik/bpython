"""Audit hooks must be able to veto changes before the syscall."""

import os
import sys
import tempfile


blocked = None


def hook(name, args):
    if name == blocked:
        raise PermissionError(name, args)


def veto(name, fn, *args):
    global blocked
    blocked = name
    try:
        fn(*args)
    except PermissionError as exc:
        assert exc.args[0] == name
        print(name, exc.args[1][1:])
    else:
        raise AssertionError(name)
    finally:
        blocked = None


sys.addaudithook(hook)
with tempfile.TemporaryDirectory() as root:
    path = os.path.join(root, "file")
    veto("open", os.open, path, os.O_CREAT | os.O_WRONLY)
    assert not os.path.exists(path)
    with open(path, "wb") as stream:
        fd = stream.fileno()
        veto("os.truncate", os.ftruncate, fd, 10)
        veto("os.truncate", os.truncate, path, 20)
        veto("os.chmod", os.fchmod, fd, 0o400)
        veto("os.chmod", os.chmod, path, 0o400)
        veto("os.chown", os.fchown, fd, -1, -1)
        veto("os.chown", os.chown, path, -1, -1)
        veto("os.chown", os.lchown, path, -1, -1)
        veto("os.utime", os.utime, path, (10, 20))
        assert os.fstat(fd).st_size == 0
