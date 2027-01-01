"""A large argument vector must survive nested calls and exceptions."""


def nested(*args):
    assert len(args) == 70000
    assert len(next(zip(*args))) == len(args)
    raise ValueError("nested")


rows = [(1,)] * 70000
for _ in range(3):
    try:
        nested(*rows)
    except ValueError as exc:
        print(exc)
    print(len(next(zip(*rows))))
