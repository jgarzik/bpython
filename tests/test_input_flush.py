"""Pipe readers need earlier output even when input has no prompt."""
import sys

events = []


class Input:
    def readline(self):
        events.append("read")
        return "answer\n"


class Output:
    def __init__(self, name):
        self.name = name

    def write(self, text):
        events.append(text)

    def flush(self):
        events.append(self.name)
        raise OSError("flush failed")


streams = sys.stdin, sys.stdout, sys.stderr
try:
    sys.stdin = Input()
    sys.stdout = Output("stdout")
    sys.stderr = Output("stderr")
    for args in ((), ("prompt",)):
        try:
            events.append(input(*args))
        except OSError as exc:
            events.append(str(exc))
finally:
    sys.stdin, sys.stdout, sys.stderr = streams
print(events)
