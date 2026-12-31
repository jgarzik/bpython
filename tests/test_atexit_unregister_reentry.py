"""Python code that runs inside atexit.unregister may use atexit itself."""
import atexit


class Callback:
    """A callback that compares equal to `Target` and can act on that."""

    def __init__(self, name, on_match=None):
        self.name = name
        self.on_match = on_match

    def __call__(self):
        print("called", self.name)

    def __eq__(self, other):
        if not isinstance(other, Target) or self.on_match is None:
            return self is other
        self.on_match()
        return True

    __hash__ = None


class Target:
    pass


def finalizer_registers():
    class Arg:
        def __del__(self):
            print("finalizer")
            atexit.register(print, "registered by the finalizer")

    def callback(arg):
        print("must not run")

    atexit.register(callback, Arg())
    atexit.unregister(callback)
    atexit._run_exitfuncs()


def comparison_unregisters_an_earlier_callback():
    first = Callback("first")
    second = Callback("second", lambda: atexit.unregister(first))
    third = Callback("third")
    for callback in (first, second, third):
        atexit.register(callback)
    atexit.unregister(Target())
    atexit._run_exitfuncs()


def comparison_registers_a_callback():
    late = Callback("late", lambda: print("late is compared too"))
    early = Callback("early", lambda: atexit.register(late))
    atexit.register(early)
    atexit.register(Callback("kept"))
    atexit.unregister(Target())
    atexit._run_exitfuncs()


def comparison_raises():
    def explode():
        raise ZeroDivisionError("from __eq__")

    atexit.register(Callback("raises", explode))
    try:
        atexit.unregister(Target())
    except ZeroDivisionError as exc:
        print("raised", exc)
    atexit._run_exitfuncs()


def callback_count():
    for callback in (print, len, print):
        atexit.register(callback)
    print("registered", atexit._ncallbacks())
    atexit.unregister(print)
    print("an unregistered slot still counts", atexit._ncallbacks())
    atexit._clear()
    print("cleared", atexit._ncallbacks())


for case in (
    finalizer_registers,
    comparison_unregisters_an_earlier_callback,
    comparison_registers_a_callback,
    comparison_raises,
    callback_count,
):
    print("--", case.__name__)
    case()
