"""Small waves of survivors should not keep rescanning old objects."""
import gc

gc.disable()
old = [[] for _ in range(50000)]
gc.collect()
gc.set_threshold(40, 2, 2)
before = gc.get_stats()
gc.enable()
young = [[] for _ in range(4000)]
gc.disable()
after = gc.get_stats()
print(after[1]["collections"] > before[1]["collections"])
print(after[2]["collections"] == before[2]["collections"])
gc.collect()
print(gc.get_stats()[2]["collections"] > after[2]["collections"])
