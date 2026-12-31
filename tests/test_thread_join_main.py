# Threads that wait for the main thread, or for one thread together: each
# must see it end, and nobody may find its lock taken by another waiter.
import subprocess
import sys
import threading
import time
import _thread

JOIN_MAIN = """
import threading, time
def wait_for(main):
    main.join()
    print(f"main ended {main.is_alive()}\\n", end="", flush=True)
for _ in range(3):
    threading.Thread(target=wait_for, args=(threading.main_thread(),)).start()
time.sleep(0.05)
print("end of main", flush=True)
"""
for _ in range(5):
    run = subprocess.run(
        [sys.executable, "-c", JOIN_MAIN], capture_output=True, text=True
    )
    print(run.returncode, run.stdout.split("\n"), run.stderr)

failures = []
threading.excepthook = lambda info: failures.append(info.exc_type.__name__)
for _ in range(100):
    target = threading.Thread(target=time.sleep, args=(0.0005,))
    target.start()
    waiters = [threading.Thread(target=target.join) for _ in range(4)]
    for waiter in waiters:
        waiter.start()
    for waiter in waiters:
        waiter.join()
print("failures", failures)

# The lock itself is an ordinary one until its thread ends.
lock = _thread._set_sentinel()
print(lock.locked(), lock.acquire(False), lock.locked(), lock.acquire(False))
lock.release()
print(lock.locked())
