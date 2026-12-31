"""ossaudiodev without a sound card: constants, arguments and errors."""
import os
import sys
import warnings

warnings.simplefilter("ignore", DeprecationWarning)
import ossaudiodev


def attempt(fn, *args):
    try:
        result = fn(*args)
    except Exception as exc:
        print(args, repr(exc), getattr(exc, "filename", None))
    else:
        print(args, type(result).__name__)


for name, value in vars(ossaudiodev).items():
    if name[0] != "_":
        print(name, value if isinstance(value, (int, list)) else type(value))
print(ossaudiodev.error is ossaudiodev.OSSAudioError, ossaudiodev.error)

for variable in ("AUDIODEV", "MIXERDEV"):
    os.environ[variable] = "/nonexistent/" + variable.lower()
for args in ((), ("x",), ("/dev/null", "r"), ("/dev/null", "rw"), ("w",),
             ("/nonexistent", "w"), ("/dev/null", "q"), (1,), ("r", None),
             ("a", "b", "c"), ("a\0", "r")):
    attempt(ossaudiodev.open, *args)
for args in ((), ("/dev/null",), ("/nonexistent",), (1,), (None,)):
    attempt(ossaudiodev.openmixer, *args)

# Any file that can be written opens as a mixer.
mixer = ossaudiodev.openmixer("/dev/null")
print(type(mixer), type(mixer).__mro__, type(mixer).__doc__)
print([name for name in vars(type(mixer)) if name[0] != "_"])
attempt(type(mixer))
queries = "controls stereocontrols reccontrols get_recsrc fileno".split()
for name in queries:
    print(name)
    attempt(getattr(mixer, name))
for name in queries[:4]:
    attempt(getattr(mixer, name), 1)
for args in ((), (-1,), (3,), (25,), (26,), ("a",), (2**31,), (2**70,)):
    attempt(mixer.get, *args)
for args in ((1,), (1, 2), (1, None), (1, (2,)), (1, (2, 3)), (1, (2, 300)),
             (1, (-1, 3)), (99, (2, 300)), (1, ("a", 3)), (1, [1, 3]),
             (1, "ab"), (1, b"ab"), (1, bytearray(b"ab")), ("x", 5)):
    attempt(mixer.set, *args)
for args in ((), (1,), ("a",)):
    attempt(mixer.set_recsrc, *args)
print(mixer.__enter__() is mixer, mixer.__exit__(1, 2, 3), mixer.close())
for name in queries + ["get", "set", "set_recsrc", "__enter__"]:
    print(name)
    attempt(getattr(mixer, name))

events = []
sys.addaudithook(lambda event, args: event == "open" and events.append(args))
with ossaudiodev.openmixer("/dev/null") as mixer:
    print(os.get_inheritable(mixer.fileno()))
attempt(ossaudiodev.open, "/dev/null", "w")
print(events)
