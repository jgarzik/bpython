"""Explicit faults report the active Python stack before termination."""

import signal
import subprocess
import sys


code = """
import faulthandler
import resource

resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
faulthandler.enable(all_threads=False)

def crash():
    faulthandler._sigsegv()

crash()
"""
result = subprocess.run(
    [sys.executable, "-E", "-c", code], capture_output=True, timeout=10
)
assert result.returncode == -signal.SIGSEGV
assert b"Fatal Python error: Segmentation fault" in result.stderr
assert b"Stack (most recent call first):" in result.stderr
assert b'File "<string>", line 9 in crash' in result.stderr
print("explicit fault ok")
