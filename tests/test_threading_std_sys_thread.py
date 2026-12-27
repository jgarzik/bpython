"""Differential regression and stress tests for dedicated OS threads,
nested-callback forks, signal delivery/masking, settrace/setprofile broadcast,
and thread-safe dict/list snapshots.
"""

import concurrent.futures
import os
import signal
import sys
import threading
import time
import _thread


# 1. Nested native-callback fork + daemon thread + worker spawn
def test_nested_callback_fork_and_daemon():
    def key_fn(x):
        pid = os.fork()
        if pid == 0:
            d = threading.Thread(target=lambda: time.sleep(60), daemon=True)
            d.start()
            res = []
            t = threading.Thread(target=lambda: res.append(_thread.get_native_id()))
            t.start()
            t.join()
            assert len(res) == 1 and res[0] != _thread.get_native_id()
            os._exit(0)
        _, st = os.waitpid(pid, 0)
        assert os.WIFEXITED(st) and os.WEXITSTATUS(st) == 0
        return x

    assert sorted([3, 1, 2], key=key_fn) == [1, 2, 3]
    print("nested_callback_fork_and_daemon ok")


# 2. Multi-level double-fork spawning threads in child and grandchild
def test_double_fork_threads():
    for _ in range(10):
        p1 = os.fork()
        if p1 == 0:
            out = []
            t1 = threading.Thread(target=lambda: out.append(1))
            t1.start()
            t1.join()
            assert out == [1]
            p2 = os.fork()
            if p2 == 0:
                out2 = []
                t2 = threading.Thread(target=lambda: out2.append(2))
                t2.start()
                t2.join()
                assert out2 == [2]
                os._exit(0)
            _, st2 = os.waitpid(p2, 0)
            assert os.WIFEXITED(st2) and os.WEXITSTATUS(st2) == 0
            os._exit(0)
        _, st1 = os.waitpid(p1, 0)
        assert os.WIFEXITED(st1) and os.WEXITSTATUS(st1) == 0
    print("double_fork_threads ok")


# 3. 16 concurrent barrier threads (with 256 KiB stack) + 300-thread churn
def test_high_concurrency_and_churn():
    n_conc = 16
    bar = threading.Barrier(n_conc)
    nids = set()
    lk = threading.Lock()

    def worker():
        nid = _thread.get_native_id()
        with lk:
            nids.add(nid)
        bar.wait(timeout=15)

    old_ss = _thread.stack_size(262144)
    try:
        ts = [threading.Thread(target=worker) for _ in range(n_conc)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        assert len(nids) == n_conc

        cnt = [0]

        def inc():
            with lk:
                cnt[0] += 1

        for _ in range(300):
            t = threading.Thread(target=inc)
            t.start()
            t.join()
        assert cnt[0] == 300
    finally:
        _thread.stack_size(old_ss)
    print("high_concurrency_and_churn ok")


# 4. sys.thread_info and real stack_size
def test_thread_info_and_stack_size():
    ti = sys.thread_info
    assert ti.name == "pthread"
    assert ti.lock in ("semaphore", "mutex+cond")
    assert ti.version is None or isinstance(ti.version, str)

    old = _thread.stack_size()
    try:
        try:
            _thread.stack_size(4096)
            assert False, "expected ValueError"
        except ValueError:
            pass
        assert _thread.stack_size(262144) == old
        out = []
        t = threading.Thread(target=lambda: out.append(42))
        t.start()
        t.join()
        assert out == [42]
    finally:
        _thread.stack_size(old)
    print("thread_info_and_stack_size ok")


# 5. settrace_all_threads & setprofile_all_threads
def test_trace_profile_all_threads():
    def prof(*args):
        pass

    def trc(*args):
        return trc

    old_p = threading.getprofile()
    old_t = threading.gettrace()
    try:
        ev1 = threading.Event()
        ev2 = threading.Event()
        seen = []

        def checker():
            seen.append((sys.getprofile(), sys.gettrace()))
            ev1.set()
            ev2.wait()
            seen.append((sys.getprofile(), sys.gettrace()))

        t = threading.Thread(target=checker)
        t.start()
        ev1.wait()
        threading.setprofile_all_threads(prof)
        threading.settrace_all_threads(trc)
        ev2.set()
        t.join()
        assert seen[0] == (None, None)
        assert seen[1] == (prof, trc)
    finally:
        threading.setprofile_all_threads(old_p)
        threading.settrace_all_threads(old_t)
    print("trace_profile_all_threads ok")


# 6. Signal-interruptible main-thread Lock/RLock + signal.pause + sigwait
def test_signal_interruption_and_masking():
    def on_alrm(sig, frame):
        raise KeyboardInterrupt

    old = signal.signal(signal.SIGALRM, on_alrm)
    try:
        lk = _thread.allocate_lock()
        lk.acquire()
        t0 = time.monotonic()
        try:
            signal.setitimer(signal.ITIMER_REAL, 0.05, 0.05)
            lk.acquire(timeout=5.0)
            assert False, "expected KeyboardInterrupt"
        except KeyboardInterrupt:
            pass
        assert time.monotonic() - t0 < 2.0
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old)

    # signal.pause() with repeating ITIMER_REAL (immune to pre-pause preemption)
    called = [False]
    old = signal.signal(signal.SIGALRM, lambda s, f: called.__setitem__(0, True))
    try:
        signal.setitimer(signal.ITIMER_REAL, 0.05, 0.05)
        signal.pause()
        assert called[0]
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old)

    # pthread_sigmask + sigwait with worker thread
    old_mask = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGUSR1})
    try:
        def send_later():
            time.sleep(0.05)
            os.kill(os.getpid(), signal.SIGUSR1)

        t = threading.Thread(target=send_later)
        t.start()
        got = signal.sigwait({signal.SIGUSR1})
        t.join()
        assert got == signal.SIGUSR1
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, old_mask)
    print("signal_interruption_and_masking ok")


# 7. Concurrent list(d)/tuple(d)/tuple(lst) snapshot safety under mutations
def test_concurrent_snapshots():
    d = {i: i for i in range(64)}
    lst = list(range(64))
    stop = threading.Event()
    errors = []

    def mutator():
        k = 100
        try:
            while not stop.is_set():
                d[k] = k
                d.pop(k - 1, None)
                lst.append(k)
                if len(lst) > 128:
                    del lst[:64]
                k += 1
        except Exception as e:
            errors.append(e)

    def reader():
        try:
            for _ in range(300):
                _ = list(d)
                _ = tuple(d)
                _ = list(d.keys())
                _ = list(d.values())
                _ = list(d.items())
                _ = tuple(lst)
        except Exception as e:
            errors.append(e)

    mt = threading.Thread(target=mutator)
    rt1 = threading.Thread(target=reader)
    rt2 = threading.Thread(target=reader)
    mt.start()
    rt1.start()
    rt2.start()
    rt1.join()
    rt2.join()
    stop.set()
    mt.join()
    assert not errors, errors
    print("concurrent_snapshots ok")


# 8. concurrent.futures ThreadPoolExecutor + ProcessPoolExecutor (fork)
def _sq(x):
    return x * x


def test_executors():
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        assert list(ex.map(_sq, range(20))) == [i * i for i in range(20)]
    ctx = __import__("multiprocessing").get_context("fork")
    with concurrent.futures.ProcessPoolExecutor(max_workers=2, mp_context=ctx) as ex:
        assert list(ex.map(_sq, range(10))) == [i * i for i in range(10)]
    print("executors ok")


if __name__ == "__main__":
    test_nested_callback_fork_and_daemon()
    test_double_fork_threads()
    test_high_concurrency_and_churn()
    test_thread_info_and_stack_size()
    test_trace_profile_all_threads()
    test_signal_interruption_and_masking()
    test_concurrent_snapshots()
    test_executors()
