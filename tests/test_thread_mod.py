import _thread
import gc
import time

# 1. Basic _thread API and attributes
assert _thread.error is RuntimeError
assert _thread.TIMEOUT_MAX == 9223372036.0
assert isinstance(_thread.get_ident(), int)
assert isinstance(_thread.get_native_id(), int)
assert _thread.daemon_threads_allowed() is True
assert _thread._is_main_interpreter() is True
assert _thread.stack_size() == 0
old = _thread.stack_size(262144)
assert old == 0
assert _thread.stack_size(0) == 262144

try:
    _thread.stack_size(1024)
    assert False
except ValueError:
    pass

# 2. LockType semantics & error messages
lk = _thread.allocate_lock()
assert isinstance(lk, _thread.LockType)
assert not lk.locked()
assert lk.acquire(False) is True
assert lk.locked()
assert lk.acquire(False) is False
assert lk.acquire(True, 0.005) is False
lk.release()
assert not lk.locked()
try:
    lk.release()
    assert False
except RuntimeError as e:
    assert str(e) == "release unlocked lock"

try:
    lk.acquire(False, 1.0)
    assert False
except ValueError as e:
    assert "non-blocking" in str(e)

try:
    lk.acquire(True, -2.0)
    assert False
except ValueError:
    pass

with lk:
    assert lk.locked()
assert not lk.locked()

# 3. RLock semantics
rl = _thread.RLock()
assert not rl._is_owned()
assert rl._recursion_count() == 0
assert rl.acquire() is True
assert rl.acquire() is True
assert rl._is_owned()
assert rl._recursion_count() == 2
state = rl._release_save()
assert not rl._is_owned()
rl._acquire_restore(state)
assert rl._is_owned()
assert rl._recursion_count() == 2
rl.release()
rl.release()
assert not rl._is_owned()
try:
    rl.release()
    assert False
except RuntimeError as e:
    assert str(e) == "cannot release un-acquired lock"


def spawn_and_join(fn, arg_list):
    """Spawns one OS thread per arg tuple and waits via _set_sentinel()."""
    sentinels = []
    ready = []
    for a in arg_list:
        r = _thread.allocate_lock()
        r.acquire()
        box = [None]

        def runner(args_tuple=a, ready_lk=r, slot=box):
            s = _thread._set_sentinel()
            s.acquire()
            slot[0] = s
            ready_lk.release()
            fn(*args_tuple)

        _thread.start_new_thread(runner, ())
        ready.append((r, box))
    for r, box in ready:
        r.acquire()
        sentinels.append(box[0])
    for s in sentinels:
        s.acquire()
        s.release()


# 4. Real multi-threaded counter protected by _thread.lock + kwargs
counter = [0]
work_lock = _thread.allocate_lock()
done_lock = _thread.allocate_lock()
done_count = [0]
all_done = _thread.allocate_lock()
all_done.acquire()


def raw_worker(n, step):
    for _ in range(n):
        with work_lock:
            counter[0] += step
    with done_lock:
        done_count[0] += 1
        if done_count[0] == 4:
            all_done.release()


for _ in range(4):
    tid = _thread.start_new_thread(raw_worker, (250,), {"step": 1})
    assert isinstance(tid, int) and tid != _thread.get_ident()

all_done.acquire()
assert counter[0] == 1000

# 5. _thread._local isolation & subclass __init__ per thread
class CustomLocal(_thread._local):
    def __init__(self, base, scale=1):
        self.val = base * scale


loc = CustomLocal(7, scale=3)
assert loc.val == 21
assert loc.__dict__ == {"val": 21}
loc.val = 99
results = []
res_lock = _thread.allocate_lock()


def local_worker(idx):
    init_v = loc.val
    loc.val = idx * 100
    time.sleep(0.005)
    after_v = loc.val
    with res_lock:
        results.append((idx, init_v, after_v))


spawn_and_join(local_worker, [(0,), (1,), (2,), (3,)])
assert loc.val == 99
assert sorted(results) == [(0, 21, 0), (1, 21, 100), (2, 21, 200), (3, 21, 300)]

# 6. _thread.exit() cleanly exits thread without traceback
exited = []


def exit_worker(idx):
    with res_lock:
        exited.append(idx)
    _thread.exit()
    with res_lock:
        exited.append(-1)


spawn_and_join(exit_worker, [(1,), (2,)])
assert sorted(exited) == [1, 2]

# 7. Concurrent GC + STW stress across real OS threads
gc_done = []


def gc_worker(wid):
    for i in range(25):
        a = []
        b = [a]
        a.append(b)
        if i % 5 == 0:
            gc.collect()
    with res_lock:
        gc_done.append(wid)


spawn_and_join(gc_worker, [(0,), (1,), (2,)])
assert sorted(gc_done) == [0, 1, 2]

# 8. Concurrent shared list & dict mutations (per-object locks)
shared_list = []
shared_dict = {}


def container_worker(wid):
    for i in range(200):
        shared_list.append((wid, i))
        shared_dict[(wid, i)] = wid * 1000 + i


spawn_and_join(container_worker, [(0,), (1,), (2,), (3,)])
assert len(shared_list) == 800
assert len(shared_dict) == 800
for w in range(4):
    for i in range(200):
        assert shared_dict[(w, i)] == w * 1000 + i

print("thread_mod ok")
