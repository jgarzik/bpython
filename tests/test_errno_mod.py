# Tests for the native `errno` module against CPython 3.12 on Linux x86_64.

import errno
import posix
import sys

# Module metadata and registration.
assert errno.__name__ == "errno"
assert sys.modules["errno"] is errno
assert "errno" in sys.builtin_module_names
assert isinstance(errno.__doc__, str)
assert "errno.ENOENT" in errno.__doc__
assert "errno.errorcode" in errno.__doc__
assert isinstance(errno.errorcode, dict)

# Public attributes: errorcode plus all integer errno constants.
public = sorted(n for n in vars(errno) if not n.startswith("_"))
int_consts = {
    n: getattr(errno, n)
    for n in public
    if type(getattr(errno, n)) is int
}
non_int = [n for n in public if type(getattr(errno, n)) is not int]
assert non_int == ["errorcode"], non_int
assert len(int_consts) == 133, len(int_consts)
assert len(errno.errorcode) == 130, len(errno.errorcode)

# Every constant maps into errorcode, and every errorcode entry points back.
for name, code in int_consts.items():
    assert code > 0, (name, code)
    assert code in errno.errorcode, (name, code)
    canonical = errno.errorcode[code]
    assert getattr(errno, canonical) == code

for code, name in errno.errorcode.items():
    assert type(code) is int
    assert type(name) is str
    assert getattr(errno, name) == code

# Aliases and their canonical names in errno.errorcode.
assert errno.EWOULDBLOCK == errno.EAGAIN == 11
assert errno.errorcode[errno.EAGAIN] == "EAGAIN"
assert errno.errorcode[errno.EWOULDBLOCK] == "EAGAIN"

assert errno.EDEADLK == errno.EDEADLOCK == 35
assert errno.errorcode[errno.EDEADLK] == "EDEADLOCK"
assert errno.errorcode[errno.EDEADLOCK] == "EDEADLOCK"

assert errno.EOPNOTSUPP == errno.ENOTSUP == 95
assert errno.errorcode[errno.EOPNOTSUPP] == "ENOTSUP"
assert errno.errorcode[errno.ENOTSUP] == "ENOTSUP"

aliases = sorted(
    name for name, code in int_consts.items()
    if errno.errorcode[code] != name
)
assert aliases == ["EDEADLK", "EOPNOTSUPP", "EWOULDBLOCK"], aliases
assert errno.errorcode.get(999999) is None

# OSError subclass selection for errno constants.
SUBCLASS_CASES = [
    (errno.EAGAIN, BlockingIOError),
    (errno.EWOULDBLOCK, BlockingIOError),
    (errno.EALREADY, BlockingIOError),
    (errno.EINPROGRESS, BlockingIOError),
    (errno.EPIPE, BrokenPipeError),
    (errno.ESHUTDOWN, BrokenPipeError),
    (errno.ECHILD, ChildProcessError),
    (errno.ECONNABORTED, ConnectionAbortedError),
    (errno.ECONNREFUSED, ConnectionRefusedError),
    (errno.ECONNRESET, ConnectionResetError),
    (errno.EEXIST, FileExistsError),
    (errno.ENOENT, FileNotFoundError),
    (errno.EINTR, InterruptedError),
    (errno.EISDIR, IsADirectoryError),
    (errno.ENOTDIR, NotADirectoryError),
    (errno.EACCES, PermissionError),
    (errno.EPERM, PermissionError),
    (errno.ESRCH, ProcessLookupError),
    (errno.ETIMEDOUT, TimeoutError),
    (errno.EINVAL, OSError),
    (errno.EBADF, OSError),
    (errno.EIO, OSError),
    (errno.ENOSPC, OSError),
    (errno.ENOTSUP, OSError),
    (errno.ERFKILL, OSError),
]

for code, expected_cls in SUBCLASS_CASES:
    exc = OSError(code, "test")
    assert type(exc) is expected_cls, (code, type(exc), expected_cls)
    assert exc.errno == code
    assert exc.errno in errno.errorcode

# Real filesystem OSError carries matching errno values.
missing_path = "/nonexistent_bpython_errno_mod_test_path_98765"
try:
    open(missing_path)
    assert False, "expected FileNotFoundError"
except FileNotFoundError as exc:
    assert exc.errno == errno.ENOENT
    assert errno.errorcode[exc.errno] == "ENOENT"

try:
    posix.stat(missing_path)
    assert False, "expected FileNotFoundError"
except FileNotFoundError as exc:
    assert exc.errno == errno.ENOENT
    assert errno.errorcode[exc.errno] == "ENOENT"

try:
    posix.open(".", posix.O_WRONLY)
    assert False, "expected IsADirectoryError"
except IsADirectoryError as exc:
    assert exc.errno == errno.EISDIR
    assert errno.errorcode[exc.errno] == "EISDIR"

# Print full tables so differential runs catch any constant or mapping drift.
print("doc:", repr(errno.__doc__))
print("consts:", len(int_consts))
for name in sorted(int_consts):
    print(name, int_consts[name])
print("errorcode:", len(errno.errorcode))
for code in sorted(errno.errorcode):
    print(code, errno.errorcode[code])
print("aliases:", aliases)
print("OK")
