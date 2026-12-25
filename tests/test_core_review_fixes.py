"""Regression tests for all 16 findings from the 2026-12-24 core review.

Each test prints a deterministic pass line so `tools/difftest.py` verifies
behavioral parity between CPython 3.12 and bpython.
"""

from concurrent.futures import ThreadPoolExecutor
import gc
import os
import queue
import shlex
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata

PY = sys.executable


def test_01_blocking_read_with_stw_gc():
    r, w = os.pipe()

    def worker():
        time.sleep(0.03)
        for _ in range(3):
            cyc = []
            for _ in range(2000):
                a = []
                a.append(a)
                cyc.append(a)
            del cyc
            gc.collect()
        os.write(w, b"X")

    th = threading.Thread(target=worker)
    th.start()
    data = os.read(r, 1)
    th.join()
    os.close(r)
    os.close(w)
    assert data == b"X"
    print("PASS 01")


def test_02_signals_default_and_eintr():
    # Ignorable SIG_DFL signals must NOT terminate the process.
    signal.raise_signal(signal.SIGCHLD)
    signal.raise_signal(signal.SIGWINCH)

    for sig in (signal.SIGTERM, signal.SIGHUP):
        p = subprocess.Popen(
            [PY, "-c", "print('R', flush=True)\nwhile True: pass"],
            stdout=subprocess.PIPE,
            text=True,
        )
        assert p.stdout.readline().strip() == "R"
        p.send_signal(sig)
        rc = p.wait(timeout=5)
        p.stdout.close()
        assert rc == -sig, (sig, rc)

    p = subprocess.Popen(
        [PY, "-c", "import os; r, w = os.pipe(); print('R', flush=True)\ntry:\n os.read(r, 1)\nexcept KeyboardInterrupt:\n print('INT')"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    assert p.stdout.readline().strip() == "R"
    time.sleep(0.05)
    p.send_signal(signal.SIGINT)
    out, err = p.communicate(timeout=5)
    assert out.strip() == "INT", (out, err, p.returncode)

    p2 = subprocess.Popen(
        [PY, "-c", "import os; r, w = os.pipe(); print('R', flush=True); os.read(r, 1)"],
        stdout=subprocess.PIPE,
        text=True,
    )
    assert p2.stdout.readline().strip() == "R"
    time.sleep(0.05)
    p2.send_signal(signal.SIGTERM)
    rc2 = p2.wait(timeout=5)
    p2.stdout.close()
    assert rc2 == -signal.SIGTERM, rc2
    print("PASS 02")


def test_03_and_09_inherited_and_append_stdio():
    qpy = shlex.quote(PY)
    with tempfile.TemporaryDirectory() as d:
        f1 = os.path.join(d, "merged.txt")
        subprocess.check_call(
            f"{qpy} -c \"import sys; print('l1', flush=True); print('l2', flush=True); print('err', file=sys.stderr, flush=True)\" > {shlex.quote(f1)} 2>&1",
            shell=True,
        )
        assert open(f1).read() == "l1\nl2\nerr\n", repr(open(f1).read())

        f2 = os.path.join(d, "seq.txt")
        subprocess.check_call(
            f"{{ echo header; {qpy} -c \"print('mid')\"; echo trailer; }} > {shlex.quote(f2)}",
            shell=True,
        )
        assert open(f2).read() == "header\nmid\ntrailer\n", repr(open(f2).read())

        f3 = os.path.join(d, "append.txt")
        open(f3, "w").write("first\n")
        subprocess.check_call(
            f"{qpy} -c \"print('second')\" >> {shlex.quote(f3)}",
            shell=True,
        )
        assert open(f3).read() == "first\nsecond\n", repr(open(f3).read())

    r = subprocess.run(
        [PY, "-c", "import sys\nclass B:\n def write(self, s): return len(s)\n def flush(self): raise OSError(22, 'bad')\nsys.stdout = B()"],
        capture_output=True,
        text=True,
    )
    assert r.returncode == 120, (r.returncode, r.stderr)
    print("PASS 03_09")


def test_04_concurrent_bytearray_writes():
    ba = bytearray(8)
    lost = [0, 0, 0, 0]

    def worker(k):
        n = 0
        for i in range(100000):
            v = (i + k) & 255
            ba[k] = v
            if ba[k] != v:
                n += 1
        lost[k] = n

    ts = [threading.Thread(target=worker, args=(k,)) for k in range(4)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert lost == [0, 0, 0, 0], lost
    print("PASS 04")


def test_05_and_08_large_block_reuse_and_cross_thread_frees():
    # 500 x 64 KiB cumulative growth allocates ~8 GiB if old buffers aren't reused.
    chunk = b"a" * 65536
    b = b""
    for _ in range(500):
        b = b + chunk
    assert len(b) == 500 * 65536
    del b

    # 300 x 4 MiB = 1.2 GiB across threads exceeds the 1 GiB heap without reuse.
    q = queue.Queue(maxsize=1)

    def producer():
        for _ in range(300):
            q.put(bytearray(4 * 1024 * 1024))
        q.put(None)

    th = threading.Thread(target=producer)
    th.start()
    count = 0
    while True:
        buf = q.get()
        if buf is None:
            break
        count += 1
        del buf
    th.join()
    assert count == 300
    print("PASS 05_08")


def test_06_unlimited_locks():
    locks = [threading.Lock() for _ in range(3000)]
    locks[-1].acquire()
    assert locks[-1].locked()
    locks[-1].release()
    with ThreadPoolExecutor(4) as ex:
        res = list(ex.map(lambda x: x + 1, range(3000)))
    assert len(res) == 3000 and res[0] == 1 and res[-1] == 3000
    print("PASS 06")


def test_07_many_blocked_threads_no_hang():
    old_ss = threading.stack_size(256 * 1024)
    ev = threading.Event()
    started = []
    hit_limit = False
    try:
        for _ in range(450):
            t = threading.Thread(target=ev.wait)
            try:
                t.start()
                started.append(t)
            except RuntimeError as e:
                assert "can't start new thread" in str(e), str(e)
                hit_limit = True
                break
    finally:
        ev.set()
        for t in started:
            t.join()
        threading.stack_size(old_ss)
    assert len(started) >= 8 and (hit_limit or len(started) == 450)
    done = []
    t2 = threading.Thread(target=lambda: done.append(1))
    t2.start()
    t2.join()
    assert done == [1]
    print("PASS 07")


def test_10_hash_seed():
    env_clean = {k: v for k, v in os.environ.items() if k != "PYTHONHASHSEED"}
    vals = {
        subprocess.check_output([PY, "-c", "print(hash('abc'))"], env=env_clean, text=True).strip()
        for _ in range(3)
    }
    assert len(vals) > 1, vals
    h7a = subprocess.check_output([PY, "-c", "print(hash('abc'))"], env={**env_clean, "PYTHONHASHSEED": "7"}, text=True).strip()
    h7b = subprocess.check_output([PY, "-c", "print(hash('abc'))"], env={**env_clean, "PYTHONHASHSEED": "7"}, text=True).strip()
    h8 = subprocess.check_output([PY, "-c", "print(hash('abc'))"], env={**env_clean, "PYTHONHASHSEED": "8"}, text=True).strip()
    assert h7a == h7b and h7a != h8
    print("PASS 10")


def test_11_isolation_flags():
    with tempfile.TemporaryDirectory() as d:
        open(os.path.join(d, "colorsys.py"), "w").write("HIJACKED = True\n")
        script = os.path.join(d, "main.py")
        open(script, "w").write(
            "import sys, colorsys\n"
            "print(hasattr(colorsys, 'HIJACKED'), sys.flags.isolated, "
            "sys.flags.safe_path, sys.flags.ignore_environment, sys.flags.optimize)\n"
        )
        env_base = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONOPTIMIZE")}
        out_i = subprocess.check_output(
            [PY, "-I", script],
            env={**env_base, "PYTHONPATH": d, "PYTHONOPTIMIZE": "2"},
            text=True,
        ).strip()
        assert out_i == "False 1 True 1 0", out_i

        out_p = subprocess.check_output([PY, "-P", script], env=env_base, text=True).strip()
        assert out_p == "False 0 True 0 0", out_p

        out_e = subprocess.check_output(
            [PY, "-E", "-c", "import sys; print(sys.flags.optimize, sys.flags.ignore_environment, repr(sys.path))"],
            env={**env_base, "PYTHONPATH": d, "PYTHONOPTIMIZE": "2"},
            text=True,
        ).strip()
        assert out_e.startswith("0 1 ") and d not in out_e, out_e
    print("PASS 11")


def test_12_gc_no_starvation():
    prog = [0]
    stop = [False]
    ready = threading.Event()

    def worker():
        ready.set()
        while not stop[0]:
            prog[0] += 1

    th = threading.Thread(target=worker)
    th.start()
    ready.wait()
    t0 = time.monotonic()
    gcs = 0
    while (time.monotonic() - t0 < 0.25 or prog[0] < 100) and time.monotonic() - t0 < 5.0:
        gc.collect()
        gcs += 1
    stop[0] = True
    th.join()
    assert gcs > 0 and prog[0] >= 100, (gcs, prog[0])
    print("PASS 12")


def test_13_atexit_after_threads():
    out = subprocess.check_output(
        [PY, "-c", "import threading, atexit, time\natexit.register(lambda: print('atexit'))\ndef w(): time.sleep(0.1); print('worker')\nthreading.Thread(target=w).start()"],
        text=True,
    ).strip().splitlines()
    assert out == ["worker", "atexit"], out
    print("PASS 13")


def test_14_excepthook_and_stderr_none():
    r1 = subprocess.run(
        [PY, "-c", "import sys\nsys.excepthook = lambda t, v, tb: print('HOOK', t.__name__, v)\nraise ValueError('boom')"],
        capture_output=True,
        text=True,
    )
    assert r1.returncode == 1 and r1.stdout.strip() == "HOOK ValueError boom" and r1.stderr == ""

    r2 = subprocess.run(
        [PY, "-c", "import sys; sys.stderr = None; raise ValueError('quiet')"],
        capture_output=True,
        text=True,
    )
    assert r2.returncode == 1 and r2.stderr == ""
    print("PASS 14")


def test_15_and_16_cli_options_and_stdin():
    assert subprocess.check_output([PY, "-X", "utf8", "-c", "import sys; print(sys._xoptions.get('utf8'), sys.flags.utf8_mode)"], text=True).strip() == "True 1"
    # -X utf8=0 must override PYTHONUTF8=1
    env_u8 = {**os.environ, "PYTHONUTF8": "1"}
    assert subprocess.check_output([PY, "-X", "utf8=0", "-c", "import sys; print(sys.flags.utf8_mode)"], env=env_u8, text=True).strip() == "0"
    assert subprocess.check_output([PY, "-bb", "-c", "import sys; print(sys.flags.bytes_warning)"], text=True).strip() == "2"
    assert subprocess.check_output([PY, "-Bc", "print(42)"], text=True).strip() == "42"
    assert subprocess.run([PY, "-h"], capture_output=True, text=True).returncode == 0
    assert subprocess.check_output([PY], input="print(99)\n", text=True).strip() == "99"
    # -x must preserve line numbers (line 2 stays line 2)
    with tempfile.TemporaryDirectory() as d:
        sf = os.path.join(d, "skip.py")
        open(sf, "w").write("not valid python\nraise ValueError('line2')\n")
        rx = subprocess.run([PY, "-x", sf], capture_output=True, text=True)
        assert rx.returncode == 1 and "line 2" in rx.stderr, rx.stderr
    # Hangul and CJK Unified Ideograph lookups are strictly uppercase-only.
    for bad in ("hangul syllable ga", "CJK UNIFIED IDEOGRAPH-4e00"):
        try:
            unicodedata.lookup(bad)
            raise AssertionError(f"should fail: {bad}")
        except KeyError:
            pass
    assert unicodedata.lookup("HANGUL SYLLABLE GA") == "\uac00"
    assert unicodedata.lookup("CJK UNIFIED IDEOGRAPH-4E00") == "\u4e00"
    print("PASS 15_16")


if __name__ == "__main__":
    test_01_blocking_read_with_stw_gc()
    test_02_signals_default_and_eintr()
    test_03_and_09_inherited_and_append_stdio()
    test_04_concurrent_bytearray_writes()
    test_05_and_08_large_block_reuse_and_cross_thread_frees()
    test_06_unlimited_locks()
    test_07_many_blocked_threads_no_hang()
    test_10_hash_seed()
    test_11_isolation_flags()
    test_12_gc_no_starvation()
    test_13_atexit_after_threads()
    test_14_excepthook_and_stderr_none()
    test_15_and_16_cli_options_and_stdin()
