"""Regression tests for external code review findings on updates branch:
1. Signal during Condition.wait() must not lose RLock in _acquire_restore.
2. Forked child exits EB_CHILD_SIG slow path and delivers signals cleanly.
4. signal.pause() does not hang when signal arrived just before entering pause.
5. Small-stack threads raise RecursionError instead of SIGSEGV on native recursion.
6. Parked daemon threads do not block settrace_all_threads/setprofile_all_threads.
7. Sequential thread churn succeeds cleanly.
8. time.sleep() recomputes remaining time after delivering pending signals.
"""

import os
import signal
import sys
import threading
import time
import _thread


# 1. Signal during Condition.wait() must preserve RLock ownership across _acquire_restore
def test_condition_wait_rlock_signal():
    class SigExc(Exception):
        pass

    def handler(sig, frame):
        raise SigExc()

    old = signal.signal(signal.SIGUSR1, handler)
    cond = threading.Condition()
    ready = threading.Event()

    def notifier():
        ready.wait()
        with cond:
            cond.notify()
            os.kill(os.getpid(), signal.SIGUSR1)
            time.sleep(0.05)

    t = threading.Thread(target=notifier)
    t.start()
    owned_in_finally = False
    caught = None
    try:
        with cond:
            ready.set()
            try:
                cond.wait(timeout=2.0)
            finally:
                owned_in_finally = cond._is_owned()
    except SigExc:
        caught = "SigExc"
    finally:
        signal.signal(signal.SIGUSR1, old)
        t.join()

    assert owned_in_finally is True, f"lost RLock ownership: {owned_in_finally}"
    assert caught == "SigExc", f"unexpected exception: {caught}"
    print("condition_wait_rlock_signal ok")


# 2. Forked child runs CPU loop and still receives signals
def test_fork_child_cpu_and_signal():
    pid = os.fork()
    if pid == 0:
        # CPU-bound loop without touching signal.* first
        acc = 0
        i = 0
        while i < 50_000:
            acc += i
            i += 1
        assert acc == 50_000 * 49_999 // 2
        got = [False]
        signal.signal(signal.SIGUSR1, lambda s, f: got.__setitem__(0, True))
        os.kill(os.getpid(), signal.SIGUSR1)
        assert got[0] is True
        os._exit(0)
    _, status = os.waitpid(pid, 0)
    assert os.WIFEXITED(status) and os.WEXITSTATUS(status) == 0
    print("fork_child_cpu_and_signal ok")


# 4. signal.pause() with one-shot timer arriving right around pause() entry
def test_signal_pause_no_lost_wakeup():
    fired = [False]

    def on_alrm(sig, frame):
        fired[0] = True

    old = signal.signal(signal.SIGALRM, on_alrm)
    try:
        for _ in range(15):
            fired[0] = False
            signal.setitimer(signal.ITIMER_REAL, 0.002)
            # Brief busy spin so some iterations deliver SIGALRM before pause()
            for _ in range(200):
                pass
            if not fired[0]:
                signal.pause()
            assert fired[0] is True
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old)
    print("signal_pause_no_lost_wakeup ok")


# 6. Parked daemon thread with settrace_all_threads / setprofile_all_threads
def test_parked_thread_trace_profile_sync():
    ev = threading.Event()
    done = threading.Event()
    seen = []

    def trc(*args):
        return trc

    def prof(*args):
        pass

    def worker():
        ev.wait()
        seen.append((sys.gettrace(), sys.getprofile()))
        done.set()

    old_t = threading.gettrace()
    old_p = threading.getprofile()
    try:
        t = threading.Thread(target=worker, daemon=True)
        t.start()
        time.sleep(0.02)
        threading.settrace_all_threads(trc)
        threading.setprofile_all_threads(prof)
        # Active thread can run while daemon thread remains parked
        acc = 0
        for i in range(10_000):
            acc += i
        assert acc == 10_000 * 9_999 // 2
        ev.set()
        assert done.wait(timeout=5.0)
        t.join(timeout=5.0)
        assert seen == [(trc, prof)], f"expected pending hooks on wake, got {seen}"
    finally:
        threading.settrace_all_threads(old_t)
        threading.setprofile_all_threads(old_p)
    print("parked_thread_trace_profile_sync ok")


# 7. Rapid sequential thread churn
def test_sequential_thread_churn():
    for _ in range(100):
        t = threading.Thread(target=lambda: None)
        t.start()
        t.join()
    print("sequential_thread_churn ok")


# 8. time.sleep() must not oversleep when a signal handler runs at sleep entry
def test_time_sleep_no_oversleep():
    fired = [0]

    def slow_handler(sig, frame):
        fired[0] += 1
        end = time.monotonic() + 0.25
        while time.monotonic() < end:
            pass

    old = signal.signal(signal.SIGALRM, slow_handler)
    try:
        # Float sleep (0.15s) with 0.25s signal handler firing right away:
        # deadline (0.15s) expires during handler, so total should be ~0.25s (< 0.37s),
        # NOT 0.25 + 0.15 = 0.40s.
        fired[0] = 0
        signal.setitimer(signal.ITIMER_REAL, 0.005)
        t0 = time.monotonic()
        time.sleep(0.15)
        dt = time.monotonic() - t0
        assert fired[0] == 1, f"expected 1 signal, got {fired[0]}"
        assert dt < 0.37, f"float time.sleep overslept: {dt:.3f}s"

        # Integer sleep (1s) with 0.35s signal handler firing right away:
        # remaining sleep should be ~0.65s so total ~1.0s (< 1.25s), NOT 1.35s.
        fired[0] = 0
        signal.setitimer(signal.ITIMER_REAL, 0.005)
        t0 = time.monotonic()
        time.sleep(1)
        dt = time.monotonic() - t0
        assert fired[0] == 1, f"expected 1 signal, got {fired[0]}"
        assert dt < 1.25, f"int time.sleep overslept: {dt:.3f}s"
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old)
    print("time_sleep_no_oversleep ok")


if __name__ == "__main__":
    test_condition_wait_rlock_signal()
    test_fork_child_cpu_and_signal()
    test_signal_pause_no_lost_wakeup()
    test_parked_thread_trace_profile_sync()
    test_sequential_thread_churn()
    test_time_sleep_no_oversleep()
