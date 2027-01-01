# bytes() checks the source's length hint after acquiring its iterator.
class Source:
    def __init__(self, hint):
        self.hint = hint

    def __iter__(self):
        print("iter")
        return iter([65, 66])

    def __length_hint__(self):
        print("hint")
        return self.hint


for hint in (1 << 61, 1 << 70, -1, 0, 5):
    try:
        print(bytes(Source(hint)))
    except (MemoryError, OverflowError, ValueError) as error:
        print(type(error).__name__, str(error))
