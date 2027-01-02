"""Check faulthandler's escaped file names and code point limit."""

import faulthandler
import tempfile
import types


def dump(stream):
    faulthandler.dump_traceback(stream, all_threads=False)


for filename in (
    "a\x01\x7f\xff\u0100\uffff\U00010000\U0010ffff.py",
    "a" * 499 + "\U0001f600",
    "a" * 499 + "\U0001f600z",
):
    code = dump.__code__.replace(co_filename=filename)
    with tempfile.TemporaryFile() as stream:
        types.FunctionType(code, globals())(stream)
        stream.seek(0)
        line = stream.read().splitlines()[1]
        print(len(line), line[-94:])
