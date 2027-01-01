# User guide

Running bpython: the command line, the REPL, `.pyc` files, and
environment variables. Build instructions are in
[CONTRIBUTING.md](../CONTRIBUTING.md).

## Installing

Prebuilt packages for Linux x86-64 and arm64 are attached to each
GitHub release:

- `.tar.gz` — a `usr/` tree to unpack under `/`.
- `.deb` — `sudo apt install ./bpython_<version>-1_<arch>.deb`.
- `.rpm` — `sudo dnf install ./bpython-<version>-1.<arch>.rpm`.

All layouts install the binary at `/usr/bin/bpython` and the
vendored standard library at `/usr/lib/bpython/stdlib`. Verify a
download with the release's `SHA256SUMS.txt`.

## Running scripts

```sh
./bpython script.py                 # compile and run .py directly
./bpython -c "print(1 + 2)"         # run a command string
./bpython -m unittest test_dict     # run a module with -m
./bpython -                        # read a program from stdin
```

With no arguments, bpython starts the interactive REPL. Use
`-i script.py` to run a script and then enter the REPL.

## Command-line options

Options may be bundled (`-BS`), except those that take a value.

| Option | Effect |
|--------|--------|
| `-B` | Do not write `__pycache__` bytecode files |
| `-E` | Ignore `PYTHON*` environment variables |
| `-I` | Isolated mode: `-E`, `-s`, `-P`, and no user site |
| `-P` | Do not prepend the script directory to `sys.path` |
| `-R` | Randomize hash seeds |
| `-S` | Do not import `site` |
| `-s` | Do not add the user site directory |
| `-u` | Unbuffered stdout and stderr |
| `-q` | Quiet import banner |
| `-x` | Skip the first line of a script |
| `-i` | Enter the REPL after running |
| `-V`, `--version` | Print the version and exit |
| `-h`, `--help` | Print the options and exit |
| `--help-env`, `--help-xoptions`, `--help-all` | Print the environment variables, the `-X` options, or everything |
| `--check-hash-based-pycs` | `default`, `always`, or `never` |

`-O`, `-b`, `-v`, `-d`, `-W`, and `-X` are accepted for CPython
compatibility; only `-x` and `-i` change behavior.

## Bytecode

bpython compiles the main script from source even when a cached copy
exists. Pass a CPython 3.12 `.pyc` path directly to run bytecode. Imports
use cached bytecode when available.
Pass `-B` to keep `__pycache__` untouched. Hash-based `.pyc` files
follow `--check-hash-based-pycs`.

## Environment variables

| Variable | Effect |
|----------|--------|
| `PYTHONHASHSEED` | Hash seed; `random` or unset draws OS randomness |
| `PYTHONUTF8` | `1` enables UTF-8 mode, `0` disables it |
| `PYTHONCOERCECLOCALE` | `0` disables C-locale coercion |
| `PYTHONMALLOC` | Allocator selection (see `sys` docs) |
| `PYTHONPATH` | Additional import paths |

Use `-E` or `-I` to ignore all of them.

## Threads

Python threads are real OS threads; there is no GIL. Mutable
containers take per-object locks, so sharing a list or dict between
threads is safe, but iteration and bulk operations see a snapshot
taken under the lock. `os.fork()` is safe from multiple threads.

Importing an extension module, or calling a function of
`ctypes.pythonapi`, turns a GIL on for the rest of the process. Threads then
take turns as in CPython, at the pace of `sys.setswitchinterval()`. Only one
interpreter of a process can use extension modules; in a second one, their
import fails with `ImportError`.
