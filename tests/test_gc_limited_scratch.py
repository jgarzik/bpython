"""Collect cycles after the process lowers its address-space limit."""

import gc
import resource

gc.disable()
leaf = []
chain = leaf
for _ in range(60000):
    chain = [chain]

cycle = []
cycle.append(cycle)
del cycle
_, hard = resource.getrlimit(resource.RLIMIT_AS)
resource.setrlimit(resource.RLIMIT_AS, (1000 << 20, hard))
print(gc.collect() >= 1)
for _ in range(60000):
    chain = chain[0]
print(chain is leaf)
