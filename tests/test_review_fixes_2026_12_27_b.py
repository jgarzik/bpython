"""Differential regression tests for all 23 findings in the 2026-12-27 review."""

import errno
import fcntl
import mmap
import os
import pty
import readline
import select
import shutil
import signal
import socket
import ssl
import struct
import subprocess
import sys
import tempfile
import termios
import threading
import time
import warnings
import xml.etree.ElementTree as ET


def run_pty(code, actions, timeout=10.0):
    """Run `code` in a PTY with controlling tty."""
    m, s = pty.openpty()

    def preexec():
        fcntl.ioctl(0, termios.TIOCSCTTY, 0)

    env = dict(os.environ, TERM="xterm-256color", LANG="C.UTF-8")
    p = subprocess.Popen(
        [sys.executable, "-c", code],
        stdin=s,
        stdout=s,
        stderr=s,
        env=env,
        start_new_session=True,
        preexec_fn=preexec,
    )
    os.close(s)
    out = b""
    for wait_bytes, fn in actions:
        if wait_bytes:
            deadline = time.monotonic() + timeout
            while wait_bytes not in out and time.monotonic() < deadline:
                r, _, _ = select.select([m], [], [], 0.02)
                if r:
                    try:
                        d = os.read(m, 65536)
                        if not d:
                            break
                        out += d
                    except OSError:
                        break
                if p.poll() is not None:
                    break
        fn(m, p)
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        r, _, _ = select.select([m], [], [], 0.05)
        if r:
            try:
                d = os.read(m, 65536)
                if not d:
                    break
                out += d
            except OSError:
                break
        elif p.poll() is not None:
            break
    try:
        p.wait(timeout=3.0)
    except subprocess.TimeoutExpired:
        p.kill()
        p.wait()
        os.close(m)
        raise AssertionError(f"PTY subprocess timed out: out={out!r}")
    os.close(m)
    return p.returncode, out


# ---- Finding #1: Non-UTF-8 AF_UNIX socket paths and xattr names --------

def test_non_utf8_socket_and_xattr():
    with tempfile.TemporaryDirectory() as td:
        srv_path = os.path.join(td, "srv")
        cli_path = os.fsencode(os.path.join(td, "cli_")) + b"\xff"
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        srv.bind(srv_path)
        srv.listen(1)
        cli = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        cli.bind(cli_path)
        cli.connect(srv_path)
        conn, addr = srv.accept()
        assert addr == os.fsdecode(cli_path)
        assert conn.getpeername() == os.fsdecode(cli_path)
        assert cli.getsockname() == os.fsdecode(cli_path)
        cli.sendall(b"hi")
        data, anc, flags, raddr = conn.recvmsg(16)
        assert data == b"hi"
        conn.close()
        cli.close()
        srv.close()

        fp = os.path.join(td, "xfile")
        with open(fp, "wb") as f:
            f.write(b"x")
        xname = b"user.\xff"
        try:
            os.setxattr(fp, xname, b"val")
        except OSError as e:
            if e.errno not in (errno.EOPNOTSUPP, errno.ENOTSUP, errno.EPERM):
                raise
        else:
            names = os.listxattr(fp)
            assert os.fsdecode(xname) in names
            assert os.getxattr(fp, os.fsdecode(xname)) == b"val"
            dst = os.path.join(td, "xfile2")
            shutil.copy2(fp, dst)
            assert os.getxattr(dst, xname) == b"val"


# ---- Finding #2: Worker-thread fork does not run parent cleanup --------

def test_worker_thread_fork_cleanup():
    r = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import os, sys, tempfile, threading\n"
                "d = tempfile.TemporaryDirectory()\n"
                "sys.stdout.write('ONCE\\n')\n"
                "child_pid = [None]\n"
                "def worker():\n"
                "    pid = os.fork()\n"
                "    if pid == 0:\n"
                "        return\n"
                "    child_pid[0] = pid\n"
                "t = threading.Thread(target=worker)\n"
                "t.start(); t.join()\n"
                "_, st = os.waitpid(child_pid[0], 0)\n"
                "assert os.WIFEXITED(st) and os.WEXITSTATUS(st) == 0\n"
                "assert os.path.exists(d.name)\n"
                "d.cleanup()\n"
            ),
        ],
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert r.returncode == 0, r.stderr
    assert r.stdout == "ONCE\n", repr(r.stdout)


# ---- Finding #3: pty.fork(), os.setsid, getsid, setpgrp, etc. ----------

def test_pty_fork_and_session_apis():
    for name in ("setsid", "getsid", "setpgrp", "setgroups", "initgroups", "login_tty"):
        assert hasattr(os, name), f"missing os.{name}"
    assert os.getsid(0) == os.getsid(os.getpid())
    pid, fd = pty.fork()
    if pid == 0:
        os.write(1, b"PTY_CHILD_OK\n")
        os._exit(0)
    out = b""
    while True:
        try:
            d = os.read(fd, 1024)
            if not d:
                break
            out += d
        except OSError:
            break
    os.close(fd)
    _, st = os.waitpid(pid, 0)
    assert os.WIFEXITED(st) and os.WEXITSTATUS(st) == 0
    assert b"PTY_CHILD_OK" in out


# ---- Finding #4: -m pkg fork with daemon thread + ThreadPoolExecutor ---

def test_module_mode_fork_shutdown():
    with tempfile.TemporaryDirectory() as td:
        pkg = os.path.join(td, "fpkg")
        os.mkdir(pkg)
        with open(os.path.join(pkg, "__init__.py"), "w") as f:
            f.write("")
        with open(os.path.join(pkg, "__main__.py"), "w") as f:
            f.write(
                "import os, threading, time\n"
                "from concurrent.futures import ThreadPoolExecutor\n"
                "pid = os.fork()\n"
                "if pid == 0:\n"
                "    t = threading.Thread(target=time.sleep, args=(30,), daemon=True)\n"
                "    t.start()\n"
                "    ex = ThreadPoolExecutor(max_workers=1)\n"
                "    assert ex.submit(lambda: 42).result() == 42\n"
                "else:\n"
                "    _, st = os.waitpid(pid, 0)\n"
                "    assert os.WIFEXITED(st) and os.WEXITSTATUS(st) == 0\n"
                "    print('MOD_FORK_OK')\n"
            )
        r = subprocess.run(
            [sys.executable, "-m", "fpkg"],
            env=dict(os.environ, PYTHONPATH=td),
            capture_output=True,
            text=True,
            timeout=10,
        )
        assert r.returncode == 0 and "MOD_FORK_OK" in r.stdout, (r.returncode, r.stdout, r.stderr)

    # Also verify exec(gen_func.__code__) returns None (not a generator)
    def _gen_fn():
        yield 1
    assert exec(_gen_fn.__code__) is None
    assert eval(compile("6 * 7", "<e>", "eval")) == 42


# ---- Finding #5: Double fork + grandchild threading --------------------

def test_double_fork_grandchild_thread():
    code = (
        "import os, threading\n"
        "p1 = os.fork()\n"
        "if p1 == 0:\n"
        "    p2 = os.fork()\n"
        "    if p2 == 0:\n"
        "        res = []\n"
        "        t = threading.Thread(target=lambda: res.append(99))\n"
        "        t.start(); t.join()\n"
        "        os._exit(0 if res == [99] else 2)\n"
        "    _, st2 = os.waitpid(p2, 0)\n"
        "    os._exit(0 if (os.WIFEXITED(st2) and os.WEXITSTATUS(st2) == 0) else 3)\n"
        "_, st1 = os.waitpid(p1, 0)\n"
        "assert os.WIFEXITED(st1) and os.WEXITSTATUS(st1) == 0\n"
    )
    for _ in range(10):
        r = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
            timeout=10,
        )
        assert r.returncode == 0, r.stderr


# ---- Findings #6, #16, #22 (curses): MT curses, addnstr chars, NUL -----

def test_curses_mt_addnstr_and_nul():
    mt_code = (
        "import curses, threading\n"
        "s = curses.initscr()\n"
        "errs = []\n"
        "def worker(tid):\n"
        "    try:\n"
        "        for i in range(60):\n"
        "            w = curses.newwin(4, 10, tid * 4, 0)\n"
        "            w.addstr(0, 0, f'T{tid}:{i}')\n"
        "            w.noutrefresh()\n"
        "            del w\n"
        "    except Exception as e:\n"
        "        errs.append(e)\n"
        "ts = [threading.Thread(target=worker, args=(i,)) for i in range(4)]\n"
        "for t in ts: t.start()\n"
        "for t in ts: t.join()\n"
        "curses.endwin()\n"
        "assert not errs, errs\n"
        "print('MT_CURSES_OK')\n"
    )
    rc, out = run_pty(mt_code, [])
    assert rc == 0 and b"MT_CURSES_OK" in out, (rc, out)

    rc2, out2 = run_pty(
        (
            "import curses\n"
            "s = curses.initscr()\n"
            "s.addnstr(0, 0, '\\u00e9\\u00e9\\u00e9', 2)\n"
            "s.addnstr(1, 0, '\\u4e2d\\u4e2d', 1)\n"
            "s.insnstr(2, 0, '\\u00e9\\u00e9\\u00e9', 2)\n"
            "s.refresh()\n"
            "ok = 0\n"
            "for fn in (lambda: s.addstr('a\\x00b'), lambda: s.addnstr('a\\x00b', 1), lambda: s.addstr(b'a\\x00b')):\n"
            "    try:\n"
            "        fn()\n"
            "    except ValueError:\n"
            "        ok += 1\n"
            "curses.endwin()\n"
            "print('CURSES_CHAR_NUL', ok)\n"
        ),
        [],
    )
    assert rc2 == 0 and b"CURSES_CHAR_NUL 3" in out2, (rc2, out2)
    assert "\u00e9\u00e9".encode() in out2 and "\u00e9\u00e9\u00e9".encode() not in out2
    assert "\u4e2d".encode() in out2 and "\u4e2d\u4e2d".encode() not in out2


# ---- Findings #7, #8, #11: Direct mmap buffer export -------------------

def test_mmap_subclass_concurrent_and_perf():
    class SubMmap(mmap.mmap):
        pass

    m = SubMmap(-1, 4096)
    mv = memoryview(m)
    mv[0] = 65
    assert m[0] == 65
    struct.pack_into("<I", m, 4, 0x11223344)
    assert struct.unpack_from("<I", m, 4) == (0x11223344,)
    s1, s2 = socket.socketpair()
    s1.sendall(b"PING")
    assert s2.recv_into(mv[8:12], 4) == 4
    assert m[8:12] == b"PING"
    s1.close()
    s2.close()
    mv.release()
    m.close()

    # Finding #8: concurrent readers must not lose memoryview(mmap) stores
    mm = mmap.mmap(-1, 4096)
    mv2 = memoryview(mm)
    stop = threading.Event()

    def reader():
        while not stop.is_set():
            _ = bytes(mv2)

    ts = [threading.Thread(target=reader) for _ in range(3)]
    for t in ts:
        t.start()
    try:
        for i in range(1, 5000):
            v = i & 0xFF
            mv2[100] = v
            assert mm[100] == v, f"lost write at {i}: got {mm[100]} != {v}"
    finally:
        stop.set()
        for t in ts:
            t.join()
        mv2.release()
        mm.close()

    # Finding #11: O(1) mmap buffer export on 4 MiB map
    big = mmap.mmap(-1, 4 * 1024 * 1024)
    struct.pack_into("<I", big, 128, 0xDEADBEEF)
    t0 = time.monotonic()
    for _ in range(1000):
        assert struct.unpack_from("<I", big, 128) == (0xDEADBEEF,)
    dt = time.monotonic() - t0
    big.close()
    assert dt < 1.0, f"1000 struct.unpack_from on 4MiB mmap too slow: {dt:.3f}s"


# ---- Findings #9, #20, #21: socket EISCONN, flags, AF_UNIX sendto ------

def test_socket_eisconn_flags_and_unix_sendto():
    srvA = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srvA.bind(("127.0.0.1", 0))
    srvA.listen(1)
    srvB = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srvB.bind(("127.0.0.1", 0))
    srvB.listen(1)
    c = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    c.connect(srvA.getsockname())
    a_conn, _ = srvA.accept()
    try:
        c.connect(srvB.getsockname())
        raise AssertionError("connect on already-connected socket must raise")
    except OSError as e:
        assert e.errno == errno.EISCONN
    assert c.connect_ex(srvB.getsockname()) == errno.EISCONN
    a_conn.close()
    c.close()
    srvA.close()
    srvB.close()

    # Finding #20: MSG_PEEK on recv, recv_into, recvfrom, recvfrom_into
    s1, s2 = socket.socketpair()
    s1.send(b"abc", 0)
    assert s2.recv(2, socket.MSG_PEEK) == b"ab"
    assert s2.recv(5) == b"abc"
    s1.sendall(b"xyz", 0)
    b1 = bytearray(2)
    assert s2.recv_into(b1, 2, socket.MSG_PEEK) == 2 and bytes(b1) == b"xy"
    b2 = bytearray(5)
    assert s2.recv_into(b2, 5) == 3 and bytes(b2[:3]) == b"xyz"
    s1.close()
    s2.close()

    u1 = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    u1.bind(("127.0.0.1", 0))
    u2 = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    u2.sendto(b"hello", 0, u1.getsockname())
    d1, a1 = u1.recvfrom(3, socket.MSG_PEEK)
    d2, a2 = u1.recvfrom(16)
    assert d1 == b"hel" and d2 == b"hello" and a1 == a2
    u2.sendto(b"world", u1.getsockname())
    ub1 = bytearray(3)
    un1, ua1 = u1.recvfrom_into(ub1, 3, socket.MSG_PEEK)
    ub2 = bytearray(16)
    un2, ua2 = u1.recvfrom_into(ub2, 16)
    assert un1 == 3 and bytes(ub1) == b"wor"
    assert un2 == 5 and bytes(ub2[:5]) == b"world" and ua1 == ua2
    u1.close()
    u2.close()

    # Finding #21: AF_UNIX SOCK_DGRAM sendto / recvfrom
    with tempfile.TemporaryDirectory() as td:
        p1 = os.path.join(td, "d1")
        p2 = os.fsencode(os.path.join(td, "d2_")) + b"\xff"
        r = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        r.bind(p1)
        s = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        s.bind(p2)
        assert s.sendto(b"n", p1) == 1
        data, frm = r.recvfrom(64)
        assert data == b"n" and frm == os.fsdecode(p2)
        assert r.sendto(b"ok", 0, frm) == 2
        dback, fback = s.recvfrom(64)
        assert dback == b"ok" and fback == p1
        r.close()
        s.close()


# ---- Findings #10, #17, #18: subprocess preexec/atfork, empty strings --

def test_subprocess_and_empty_strings():
    # Finding #10
    rfd, wfd = os.pipe()
    try:
        subprocess.run(["true"], preexec_fn=lambda: os.write(wfd, b"X"), close_fds=True, check=True)
        os.close(wfd)
        wfd = -1
        assert os.read(rfd, 16) == b"X"
    finally:
        if wfd >= 0:
            os.close(wfd)
        os.close(rfd)

    r10 = subprocess.run(
        [sys.executable, "-c", "import os, sys; sys.exit(0 if not os.path.exists('/proc/self/fd/77') else 1)"],
        preexec_fn=lambda: os.dup2(1, 77),
        close_fds=True,
    )
    assert r10.returncode == 0

    # Finding #17 (run in subprocess so atfork hooks stay isolated)
    r17 = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import os, subprocess\n"
                "log = []\n"
                "os.register_at_fork(before=lambda: log.append('b1'), after_in_parent=lambda: log.append('p1'))\n"
                "os.register_at_fork(before=lambda: (_ for _ in ()).throw(ValueError('boom')))\n"
                "os.register_at_fork(before=lambda: log.append('b3'), after_in_parent=lambda: log.append('p3'))\n"
                "subprocess.run(['true'], preexec_fn=lambda: None, check=True)\n"
                "assert log == ['b3', 'b1', 'p1', 'p3'], log\n"
            ),
        ],
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert r17.returncode == 0, r17.stderr

    # Finding #18
    assert os.system("") == 0
    mfd = os.memfd_create("")
    assert mfd >= 0
    os.close(mfd)


# ---- Findings #12 & #22 (readline): signal preserves line, NUL check ---

def test_readline_signal_and_nul():
    try:
        readline.add_history("a\x00b")
        raise AssertionError("add_history accepted NUL")
    except ValueError:
        pass

    sig_code = (
        "import readline, signal\n"
        "got = []\n"
        "signal.signal(signal.SIGUSR1, lambda s, f: got.append(s))\n"
        "line = input('P>')\n"
        "print('GOT_LINE:', repr(line), 'SIGS:', len(got))\n"
    )

    def send_part_and_sig(m, p):
        os.write(m, b"hello ")
        time.sleep(0.15)
        os.kill(p.pid, signal.SIGUSR1)
        time.sleep(0.15)
        os.write(m, b"world\r")

    rc, out = run_pty(sig_code, [(b"P>", send_part_and_sig)])
    assert rc == 0 and b"GOT_LINE: 'hello world' SIGS: 1" in out, (rc, out)


# ---- Findings #13, #14, #15, #23: _elementtree -------------------------

def test_elementtree_fixes_b():
    class S(ET.Element):
        def __init__(self):
            super().__init__("p")

    s = S()
    c = ET.SubElement(s, "q", {"a": "1"})
    assert type(c) is ET.Element and c.tag == "q" and c.attrib == {"a": "1"} and len(s) == 1
    m = s.makeelement("r", {"b": "2"})
    assert type(m) is ET.Element and m.tag == "r" and m.attrib == {"b": "2"}

    tb = ET.TreeBuilder()
    tb.start("a", {})
    tb.start("b", {})
    root = tb.close()
    assert root.tag == "a" and len(root) == 1 and root[0].tag == "b"

    e = ET.fromstring("<a><b/><c/></a>")
    seen = []
    for ch in e:
        seen.append(ch.tag)
        e.clear()
    assert seen == ["b"]

    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        assert bool(ET.fromstring("<a><b/></a>")) is True
        assert bool(ET.fromstring("<a/>")) is False
        assert len(w) == 2 and all(issubclass(x.category, DeprecationWarning) for x in w)
        assert "Testing an element's truth value" in str(w[0].message)


# ---- Finding #19: SSLContext.load_dh_params & set_ecdh_curve -----------

def test_ssl_dh_and_ecdh():
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    try:
        ctx.load_dh_params("/nonexistent_dh_params_xyz")
        raise AssertionError("missing DH file must raise")
    except FileNotFoundError:
        pass
    with tempfile.NamedTemporaryFile(delete=False) as tf:
        tf.write(b"not valid pem\n")
        bad_pem = tf.name
    try:
        try:
            ctx.load_dh_params(bad_pem)
            raise AssertionError("invalid PEM must raise SSLError")
        except ssl.SSLError:
            pass
    finally:
        os.unlink(bad_pem)
    try:
        ctx.load_dh_params("/etc/hosts\x00foo")
        raise AssertionError("embedded NUL DH path must raise ValueError")
    except ValueError:
        pass
    try:
        ctx.set_ecdh_curve("nocurve_invalid_xyz")
        raise AssertionError("unknown curve must raise ValueError")
    except ValueError:
        pass
    try:
        ctx.set_ecdh_curve("sha256")
        raise AssertionError("non-curve OID must raise ValueError")
    except ValueError:
        pass
    ctx.set_ecdh_curve("prime256v1")


test_non_utf8_socket_and_xattr()
test_worker_thread_fork_cleanup()
test_pty_fork_and_session_apis()
test_module_mode_fork_shutdown()
test_double_fork_grandchild_thread()
test_curses_mt_addnstr_and_nul()
test_mmap_subclass_concurrent_and_perf()
test_socket_eisconn_flags_and_unix_sendto()
test_subprocess_and_empty_strings()
test_readline_signal_and_nul()
test_elementtree_fixes_b()
test_ssl_dh_and_ecdh()
print("ALL_2026_12_27_REVIEW_B_FIXES_OK")
