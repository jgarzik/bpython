"""Reading text does not ask for the position; only tell() does."""
import io
import os
import tempfile


class Source(io.BytesIO):
    """A seekable stream that shows when its position is asked for."""

    def tell(self):
        print("tell", end=" ")
        return super().tell()


def reads_do_not_tell():
    for read in (
        lambda f: f.read(),
        lambda f: f.read(2),
        lambda f: f.readline(),
        lambda f: next(f),
        lambda f: list(f),
    ):
        text = io.TextIOWrapper(Source(b"one\ntwo\n"), encoding="utf-8")
        print("| read:", repr(read(text)))


def tell_after_reads():
    samples = (
        ("utf-8", "h\u00e9llo\nw\u00f6rld\r\nend"),
        ("utf-16", "h\u00e9llo\nend"),
        ("utf-8-sig", "h\u00e9llo\nend"),
        ("latin-1", "h\u00e9llo\r\nend"),
    )
    for encoding, sample in samples:
        for newline in (None, ""):
            source = io.BytesIO(sample.encode(encoding))
            text = io.TextIOWrapper(source, encoding=encoding, newline=newline)
            text._CHUNK_SIZE = 4
            places = [text.tell()]
            while text.read(1):
                places.append(text.tell())
            rest = []
            for place in places:
                text.seek(place)
                rest.append(text.read())
            print(encoding, repr(newline), rest)


def descriptor_becomes_a_pipe():
    for read in (lambda f: f.readline(), lambda f: f.read()):
        with tempfile.TemporaryFile() as file:
            text = open(os.dup(file.fileno()), encoding="utf-8")
            r, w = os.pipe()
            os.write(w, b"from the pipe\n")
            os.close(w)
            os.dup2(r, text.fileno())
            os.close(r)
            with text:
                print(repr(read(text)))


reads_do_not_tell()
tell_after_reads()
descriptor_becomes_a_pipe()
