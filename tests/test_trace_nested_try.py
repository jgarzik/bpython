"""A pass inside nested exception regions still owns a line event."""
import sys


def nested():
    try:
        try:
            pass
        except Exception as ex:
            pass
    except Exception:
        pass


def trace(frame, event, arg):
    if frame.f_code is nested.__code__:
        print(event, frame.f_lineno - frame.f_code.co_firstlineno)
    return trace


sys.settrace(trace)
try:
    nested()
finally:
    sys.settrace(None)
