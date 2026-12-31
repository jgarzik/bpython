# A profiler gets the calls of every thread, so several threads change its
# tables at the same time as another one reads them.
import cProfile
import threading


def recurse(n):
    return n and recurse(n - 1)


def work():
    for _ in range(1500):
        recurse(3)
        len("x")
        sorted([2, 1])


profiler = cProfile.Profile()
profiler.enable()
threads = [threading.Thread(target=work) for _ in range(4)]
for thread in threads:
    thread.start()
for _ in range(20):
    profiler.getstats()
for thread in threads:
    thread.join()
profiler.disable()

names = {
    getattr(entry.code, "co_name", entry.code)
    for entry in profiler.getstats()
}
print("recurse" in names, "work" in names)
profiler.clear()
print(profiler.getstats())
