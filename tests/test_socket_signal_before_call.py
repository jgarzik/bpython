"""A signal that comes while a socket call is still preparing its data does not
wait for the end of the call."""
import signal
import socket
import threading


def boom(*args):
    raise KeyError("signal")


x, y = socket.socketpair()
signal.signal(signal.SIGALRM, boom)

late = []


def end_call():
    late.append(True)
    y.close()


# Ends the call after all if the signal does not.
watchdog = threading.Timer(10, end_call)
watchdog.start()

data = bytes(10**8)
signal.setitimer(signal.ITIMER_REAL, 0.005)
try:
    x.sendall(data)
except (KeyError, OSError) as e:
    print(repr(e))
watchdog.cancel()
print("late" if late else "in time")
