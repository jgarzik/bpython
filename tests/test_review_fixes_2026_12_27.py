"""Regression tests for all fixes from the 2026-12-27 external code review."""

import errno
import fcntl
import gc
import io
import mmap
import multiprocessing.shared_memory as shm
import os
import pty
import select
import signal
import socket
import sqlite3
import struct
import subprocess
import sys
import tempfile
import termios
import threading
import time
import weakref
import xml.etree.ElementTree as ET
from datetime import datetime
from zoneinfo import ZoneInfo


def run_pty(code, actions, timeout=10.0):
    """Run `code` in a PTY with controlling tty.

    Each entry in `actions` is `(wait_bytes, fn)` where `wait_bytes` (if not
    None) is waited for in PTY output before invoking `fn(master_fd, proc)`.
    """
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
        p.wait(timeout=2.0)
    except subprocess.TimeoutExpired:
        p.kill()
        p.wait()
        os.close(m)
        raise AssertionError(f"PTY subprocess timed out: out={out!r}")
    os.close(m)
    return p.returncode, out


# ---- Findings #1, #2, #4, #16: mmap + memoryview -----------------------

def test_mmap_live_and_buffers():
    # Live memoryview + struct.pack_into + BytesIO.readinto + socket.recv_into
    with tempfile.TemporaryFile() as f:
        f.write(b"\x00" * 4096)
        f.flush()
        m1 = mmap.mmap(f.fileno(), 4096, access=mmap.ACCESS_WRITE)
        m2 = mmap.mmap(f.fileno(), 4096, access=mmap.ACCESS_READ)
        try:
            mv = memoryview(m1)
            mv[0:4] = b"ABCD"
            assert m2[0:4] == b"ABCD"
            struct.pack_into(">I", mv, 4, 0x12345678)
            assert m2[4:8] == b"\x12\x34\x56\x78"
            bio = io.BytesIO(b"WXYZ")
            assert bio.readinto(mv[8:12]) == 4
            assert m2[8:12] == b"WXYZ"
            s1, s2 = socket.socketpair()
            try:
                s1.sendall(b"SOCK")
                assert s2.recv_into(mv[12:16], 4) == 4
                assert m2[12:16] == b"SOCK"
            finally:
                s1.close()
                s2.close()
            # Unmodified tail must not be clobbered by another writer
            m1[100:104] = b"TAIL"
            assert mv[100:104].tobytes() == b"TAIL"
            mv.release()
        finally:
            m1.close()
            m2.close()

    # Cross-process MAP_SHARED visibility via fork()
    with tempfile.TemporaryFile() as f:
        f.write(b"INIT" + b"\x00" * 60)
        f.flush()
        ms = mmap.mmap(f.fileno(), 64, flags=mmap.MAP_SHARED)
        try:
            mv = memoryview(ms)
            pid = os.fork()
            if pid == 0:
                mv[:4] = b"CHLD"
                os._exit(0)
            _, st = os.waitpid(pid, 0)
            assert os.WIFEXITED(st) and os.WEXITSTATUS(st) == 0
            assert bytes(mv[:4]) == b"CHLD"
            mv.release()
        finally:
            ms.close()

    # Cross-process SharedMemory visibility via subprocess attach
    sm = shm.SharedMemory(create=True, size=64)
    try:
        sm.buf[:4] = b"INIT"
        r_shm = subprocess.run(
            [
                sys.executable,
                "-c",
                (
                    "import multiprocessing.shared_memory as shm\n"
                    "from multiprocessing import resource_tracker\n"
                    f"s = shm.SharedMemory(name={sm.name!r})\n"
                    "resource_tracker.unregister(s._name, 'shared_memory')\n"
                    "assert bytes(s.buf[:4]) == b'INIT'\n"
                    "s.buf[:4] = b'SUBP'\n"
                    "s.close()\n"
                ),
            ],
            capture_output=True,
            text=True,
            timeout=10,
        )
        assert r_shm.returncode == 0, r_shm.stderr
        assert bytes(sm.buf[:4]) == b"SUBP"
    finally:
        sm.close()
        sm.unlink()

    # Finding #16: /dev/zero is a character device, not a regular file
    if os.path.exists("/dev/zero"):
        fd = os.open("/dev/zero", os.O_RDWR)
        try:
            mz = mmap.mmap(fd, 4096)
            assert mz[:8] == b"\x00" * 8
            mz[:4] = b"ZERO"
            assert mz[:4] == b"ZERO"
            mz.close()
        finally:
            os.close(fd)


def test_mmap_concurrent_close_and_exports():
    # Finding #2 & #4: concurrent close/read/write + memoryview/resize
    with tempfile.TemporaryFile() as f:
        f.write(b"a" * 4096)
        f.flush()
        for _ in range(15):
            m = mmap.mmap(f.fileno(), 4096)
            errs = []

            def reader():
                for _ in range(50):
                    try:
                        _ = m[0:16]
                    except ValueError:
                        break
                    except Exception as e:
                        errs.append(e)
                        break

            def closer():
                time.sleep(0.0005)
                try:
                    m.close()
                except BufferError:
                    pass
                except Exception as e:
                    errs.append(e)

            t1 = threading.Thread(target=reader)
            t2 = threading.Thread(target=closer)
            t1.start()
            t2.start()
            t1.join()
            t2.join()
            if not m.closed:
                m.close()
            assert not errs, f"unexpected mmap errors: {errs}"

        m = mmap.mmap(f.fileno(), 4096)
        try:
            mv = memoryview(m)
            try:
                m.resize(8192)
                raise AssertionError("resize with exported view should fail")
            except BufferError:
                pass
            mv.release()
            m.resize(8192)
            assert len(m) == 8192
        finally:
            m.close()


# ---- Findings #3, #6, #17, #21, #23: _elementtree ----------------------

def test_elementtree_fixes():
    # Finding #3: concurrent reads/writes/clears + remove() reentrancy
    root = ET.Element("root", {"k": "v"})
    errs = []

    def writer():
        try:
            for i in range(100):
                root.text = f"t{i}"
                root.tail = f"l{i}"
                root.set("k", str(i))
                root.append(ET.Element("c"))
                if i % 10 == 0:
                    root.clear()
        except Exception as e:
            errs.append(e)

    def reader():
        try:
            for _ in range(100):
                _ = root.tag
                _ = root.text
                _ = root.tail
                _ = dict(root.attrib)
                _ = len(root)
        except Exception as e:
            errs.append(e)

    ts = [threading.Thread(target=writer), threading.Thread(target=reader)]
    for th in ts:
        th.start()
    for th in ts:
        th.join()
    assert not errs, f"ElementTree race errors: {errs}"

    # clear() must replace attrib dict rather than clearing in place
    e = ET.Element("x", {"a": "1"})
    old_attrib = e.attrib
    e.clear()
    assert e.attrib == {} and old_attrib == {"a": "1"}

    # Finding #6: TreeBuilder root tracking across trailing comments/PIs
    tb = ET.TreeBuilder(insert_comments=True, insert_pis=True)
    p = ET.XMLParser(target=tb)
    p.feed("<!--pre--><root><child/></root><!--post--><?pi data?>")
    r = p.close()
    assert r.tag == "root" and len(r) == 1 and r[0].tag == "child"

    tb2 = ET.TreeBuilder()
    tb2.start("a", {})
    tb2.end("a")
    try:
        tb2.start("b", {})
        raise AssertionError("second top-level root should fail")
    except ET.ParseError:
        pass

    # Finding #17: lazy iterative iter() & itertext() on deep tree + live append
    top = ET.Element("n0")
    cur = top
    for i in range(1, 800):
        nxt = ET.SubElement(cur, f"n{i}")
        if i == 799:
            nxt.text = "leaf"
        cur = nxt
    it = top.iter()
    assert next(it).tag == "n0"
    assert sum(1 for _ in it) == 799
    assert list(top.itertext()) == ["leaf"]

    # Live child append during iter()
    live = ET.Element("root")
    c1 = ET.SubElement(live, "c1")
    seen = []
    for node in live.iter():
        seen.append(node.tag)
        if node is c1:
            ET.SubElement(live, "c2")
    assert seen == ["root", "c1", "c2"]

    # Finding #21: XMLParser.close() detaches expat handlers (no refcycle)
    gc.collect()
    gc.disable()
    try:
        parser = ET.XMLParser()
        parser.feed("<root><a/></root>")
        elem = parser.close()
        wr = weakref.ref(elem)
        del elem, parser
        assert wr() is None, "parsed tree leaked with GC disabled"
    finally:
        gc.enable()


# ---- Findings #8 (POSIX), #9, #11, #19, #22: fork/atfork/splice/subproc -

def test_posix_fork_and_subprocess():
    # Finding #8 (POSIX): splice detaches from STW so gc.collect() won't hang
    if hasattr(os, "splice"):
        r1, w1 = os.pipe()
        r2, w2 = os.pipe()
        try:
            gc_done = [False]

            def gc_and_feed():
                time.sleep(0.05)
                gc.collect()
                gc_done[0] = True
                os.write(w1, b"hello")

            th = threading.Thread(target=gc_and_feed)
            th.start()
            n = os.splice(r1, w2, 5)
            th.join()
            assert n == 5 and gc_done[0]
            assert os.read(r2, 5) == b"hello"
        finally:
            for fd in (r1, w1, r2, w2):
                os.close(fd)

    # Finding #11: sys.exit inside forked child under nested native call (map)
    r_fd, w_fd = os.pipe()
    def do_fork(_):
        pid = os.fork()
        if pid == 0:
            try:
                sys.exit(0)
            finally:
                os.write(w_fd, b"FIN")
        return pid

    pids = list(map(do_fork, [0]))
    os.close(w_fd)
    _, st = os.waitpid(pids[0], 0)
    data = os.read(r_fd, 16)
    os.close(r_fd)
    assert os.WIFEXITED(st) and os.WEXITSTATUS(st) == 0
    assert data == b"FIN"

    # Finding #19: subprocess cwd FileNotFoundError reports cwd as filename
    bad_cwd = "/nonexistent_bpython_dir_2026_12_27"
    try:
        subprocess.run([sys.executable, "-c", "pass"], cwd=bad_cwd)
        raise AssertionError("expected FileNotFoundError")
    except FileNotFoundError as e:
        assert e.filename == bad_cwd, f"bad filename: {e.filename!r}"

    # Finding #22: os.fork() inside `-q -i` interactive session continues in child
    p = subprocess.run(
        [sys.executable, "-q", "-i"],
        input=(
            "import os\n"
            "def _run():\n"
            "    pid = os.fork()\n"
            "    if pid == 0:\n"
            "        print('REPL_CHILD_OK', flush=True)\n"
            "        os._exit(0)\n"
            "    _, st = os.waitpid(pid, 0)\n"
            "    print('REPL_PARENT_OK', os.WEXITSTATUS(st), flush=True)\n"
            "\n"
            "_run()\n"
        ),
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert p.returncode == 0
    assert "REPL_CHILD_OK" in p.stdout and "REPL_PARENT_OK 0" in p.stdout

    # Finding #9: failed fork() runs parent atfork handlers
    p_af = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import os, resource\n"
                "events = []\n"
                "os.register_at_fork("
                "before=lambda: events.append('before'), "
                "after_in_parent=lambda: events.append('parent'))\n"
                "try:\n"
                "    soft, hard = resource.getrlimit(resource.RLIMIT_NPROC)\n"
                "    resource.setrlimit(resource.RLIMIT_NPROC, (0, hard))\n"
                "except (OSError, ValueError):\n"
                "    print('SKIP_RLIMIT')\n"
                "    raise SystemExit(0)\n"
                "try:\n"
                "    pid = os.fork()\n"
                "    if pid == 0: os._exit(0)\n"
                "    os.waitpid(pid, 0)\n"
                "    print('FORK_SUCCEEDED')\n"
                "except OSError:\n"
                "    assert events == ['before', 'parent'], events\n"
                "    print('ATFORK_FAIL_OK')\n"
            ),
        ],
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert p_af.returncode == 0
    assert p_af.stdout.strip() in ("ATFORK_FAIL_OK", "SKIP_RLIMIT", "FORK_SUCCEEDED")


# ---- Findings #5, #13, #20 + accept()/getsockname(): _socket -----------

def test_socket_fixes():
    # Finding #5: recvmsg / recvmsg_into return real sender address
    srv = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    cli = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        srv.bind(("127.0.0.1", 0))
        cli.bind(("127.0.0.1", 0))
        srv_addr = srv.getsockname()
        cli_addr = cli.getsockname()
        assert srv_addr[0] == "127.0.0.1" and srv_addr[1] > 0

        cli.sendto(b"msg1", srv_addr)
        data, anc, flags, addr = srv.recvmsg(64)
        assert data == b"msg1" and addr == cli_addr

        cli.sendto(b"msg2", srv_addr)
        buf = bytearray(64)
        nbytes, anc2, flags2, addr2 = srv.recvmsg_into([buf])
        assert bytes(buf[:nbytes]) == b"msg2" and addr2 == cli_addr

        # Finding #13: connected UDP socket supports getpeername()
        cli.connect(srv_addr)
        assert cli.getpeername() == srv_addr
    finally:
        srv.close()
        cli.close()

    # Finding #20: setsockopt error propagation + bytes buffer + real getsockopt
    sk = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        try:
            sk.setsockopt(socket.SOL_SOCKET, 99999, 1)
            raise AssertionError("invalid setsockopt should raise OSError")
        except OSError:
            pass
        linger = struct.pack("ii", 1, 3)
        sk.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, linger)
        got = sk.getsockopt(socket.SOL_SOCKET, socket.SO_LINGER, len(linger))
        onoff, ltime = struct.unpack("ii", got)
        assert onoff != 0 and ltime == 3
        sk.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        assert sk.getsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR) != 0
    finally:
        sk.close()

    # Predating accept() / getsockname() real IPv4 addresses
    ls = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    cs = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        ls.bind(("127.0.0.1", 0))
        ls.listen(1)
        la = ls.getsockname()
        cs.connect(la)
        conn, peer = ls.accept()
        try:
            assert peer == cs.getsockname()
            assert conn.getsockname() == la
            assert cs.getpeername() == la
        finally:
            conn.close()
    finally:
        cs.close()
        ls.close()


# ---- Findings #10, #12: readline ---------------------------------------

def test_readline_fixes():
    try:
        import readline
    except ModuleNotFoundError:
        return

    # Finding #12: long history item & long completer delims
    readline.clear_history()
    long_item = "h" * 20000
    readline.add_history(long_item)
    assert readline.get_history_item(1) == long_item
    long_delims = "".join(chr(33 + (i % 90)) for i in range(1000))
    old_delims = readline.get_completer_delims()
    try:
        readline.set_completer_delims(long_delims)
        assert readline.get_completer_delims() == long_delims
    finally:
        readline.set_completer_delims(old_delims)

    # Finding #10: Ctrl-C during input() raises KeyboardInterrupt
    rc, out = run_pty(
        (
            "import readline\n"
            "readline.clear_history()\n"
            "try:\n"
            "    input('PROMPT_READY>')\n"
            "except KeyboardInterrupt:\n"
            "    print('RL_KI', readline.get_current_history_length())\n"
        ),
        [
            (b"PROMPT_READY>", lambda m, p: os.write(m, b"abc")),
            (b"abc", lambda m, p: os.write(m, b"\x03")),
        ],
    )
    assert rc == 0 and b"RL_KI 0" in out, f"readline Ctrl-C failed: {rc} {out!r}"

    # Finding #12: 20,000-byte input line via readline on PTY
    def write_long(m, p):
        payload = b"z" * 20000 + b"\r"
        off = 0
        while off < len(payload):
            while True:
                rr, _, _ = select.select([m], [], [], 0)
                if not rr:
                    break
                try:
                    os.read(m, 65536)
                except OSError:
                    break
            off += os.write(m, payload[off : off + 256])
            time.sleep(0.002)

    rc2, out2 = run_pty(
        "import readline\ns = input('GO>')\nprint('RL_LEN', len(s), s == 'z'*20000)\n",
        [(b"GO>", write_long)],
        timeout=15.0,
    )
    assert rc2 == 0 and b"RL_LEN 20000 True" in out2


# ---- Findings #8 (curses), #14, #15: _curses ---------------------------

def test_curses_fixes():
    # Finding #8 (curses STW detach) + #15 (wide Unicode chars)
    rc, out = run_pty(
        (
            "import curses, gc, threading, time\n"
            "s = curses.initscr()\n"
            "done = [False]\n"
            "def w():\n"
            "    time.sleep(0.05)\n"
            "    gc.collect()\n"
            "    done[0] = True\n"
            "th = threading.Thread(target=w)\n"
            "th.start()\n"
            "curses.napms(250)\n"
            "th.join()\n"
            "s.addch(0, 0, '\\u2500')\n"
            "s.addch(0, 1, '\\u00e9')\n"
            "s.insch(1, 0, 'x')\n"
            "s.hline(2, 0, '-', 4)\n"
            "s.vline(3, 0, '|', 2)\n"
            "win = curses.newwin(4, 8, 0, 10)\n"
            "win.box()\n"
            "win.bkgd('.')\n"
            "s.refresh()\n"
            "win.refresh()\n"
            "curses.endwin()\n"
            "print('CURSES_OK', done[0])\n"
        ),
        [],
    )
    assert rc == 0 and b"CURSES_OK True" in out, f"curses wide/stw failed: {rc} {out!r}"
    assert "\u2500".encode() in out and "\u00e9".encode() in out

    # Finding #14: Ctrl-C during curses getch() and get_wch()
    for meth in ("getch()", "get_wch()"):
        rc_i, out_i = run_pty(
            (
                "import curses\n"
                "s = curses.initscr()\n"
                "s.addstr(0, 0, 'CUR_WAIT')\n"
                "s.refresh()\n"
                "try:\n"
                f"    s.{meth}\n"
                "    print('NO_KI')\n"
                "except KeyboardInterrupt:\n"
                "    print('CURSES_KI')\n"
                "finally:\n"
                "    curses.endwin()\n"
            ),
            [(b"CUR_WAIT", lambda m, p: (time.sleep(0.05), os.write(m, b"\x03")))],
        )
        assert rc_i == 0 and b"CURSES_KI" in out_i, f"curses {meth} KI failed: {rc_i} {out_i!r}"


# ---- Finding #18: sqlite3 adaptation exception propagation -------------

def test_sqlite3_adapt_errors():
    class Boom:
        def __conform__(self, proto):
            raise ZeroDivisionError("conform-boom")

    con = sqlite3.connect(":memory:")
    try:
        try:
            con.execute("SELECT ?", (Boom(),))
            raise AssertionError("expected ZeroDivisionError")
        except ZeroDivisionError as e:
            assert str(e) == "conform-boom"
    finally:
        con.close()

    class ProtoBoom:
        def __adapt__(self, obj):
            raise RuntimeError("adapt-boom")

    try:
        sqlite3.adapt(object(), ProtoBoom())
        raise AssertionError("expected RuntimeError")
    except RuntimeError as e:
        assert str(e) == "adapt-boom"

    class TypeErrConform:
        def __conform__(self, proto):
            raise TypeError("unsupported")

    assert sqlite3.adapt(TypeErrConform(), sqlite3.PrepareProtocol, "ALT") == "ALT"


# ---- Finding #24: zoneinfo TZif v4+ ------------------------------------

def test_zoneinfo_tzif_v4():
    hdr_v1 = b"TZif4" + b"\x00" * 15 + struct.pack(">6I", 0, 0, 0, 0, 1, 4)
    body_v1 = struct.pack(">iBB", 0, 0, 0) + b"UTC\x00"
    hdr_v2 = b"TZif4" + b"\x00" * 15 + struct.pack(">6I", 0, 0, 0, 0, 1, 4)
    body_v2 = struct.pack(">iBB", 0, 0, 0) + b"UTC\x00" + b"\nUTC0\n"
    z = ZoneInfo.from_file(io.BytesIO(hdr_v1 + body_v1 + hdr_v2 + body_v2), key="Test/V4")
    assert z.tzname(datetime(2025, 1, 1)) == "UTC"

    try:
        ZoneInfo.from_file(io.BytesIO(b"TZifA" + hdr_v1[5:] + body_v1), key="Bad")
        raise AssertionError("expected ValueError for TZifA")
    except ValueError:
        pass


test_mmap_live_and_buffers()
test_mmap_concurrent_close_and_exports()
test_elementtree_fixes()
test_posix_fork_and_subprocess()
test_socket_fixes()
test_readline_fixes()
test_curses_fixes()
test_sqlite3_adapt_errors()
test_zoneinfo_tzif_v4()
print("ALL_2026_12_27_REVIEW_FIXES_OK")
