"""Large shifts must leave the interpreter usable after allocation failure."""

import resource

_, hard = resource.getrlimit(resource.RLIMIT_AS)
resource.setrlimit(resource.RLIMIT_AS, (1000 << 20, hard))
for shift in (1 << 34, (1 << 34) + 1):
    try:
        print((-3 << shift).bit_length())
    except MemoryError:
        print("MemoryError")
    print(0 << shift, (-3 << 200) >> 200)
