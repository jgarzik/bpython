# Security policy

## Reporting a vulnerability

Please do not open public GitHub issues for suspected security
vulnerabilities.

Report vulnerabilities privately through GitHub Security Advisories for
this repository (`Security` -> `Report a vulnerability`), or contact the
maintainer directly. Include:

- A clear description of the issue and affected component.
- Minimal reproduction steps or a Python snippet that triggers the bug.
- The `bpython` commit hash, Blood toolchain version, and OS/architecture.

## Scope and project status

bpython is an active, pre-1.0 Python 3.12 interpreter and compiler. Its core
is written in safe Blood and uses no `std.Unsafe`. Thin C11 shims in
`src/ffi/` call system libraries (OpenSSL, zlib, SQLite, libffi and others)
and the operating system, and the C API loads extension modules. Safe Blood
does not protect that C code, so memory errors there are in scope.

Denial of service, panics/traps, logic flaws in built-in modules, and path
handling issues are relevant security reports too.

Do not run untrusted Python code in production expecting OS-level
isolation from the interpreter alone.
