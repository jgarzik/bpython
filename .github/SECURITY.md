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

bpython is an active, pre-1.0 Python 3.12 interpreter and compiler written
in pure safe Blood (no C FFI and no `std.Unsafe`). While memory-safety
guarantees are inherited from safe Blood, interpreter bugs such as denial
of service, panics/traps, logic flaws in built-in modules, or sandbox/path
handling issues are still relevant security reports.

Do not run untrusted Python code in production expecting OS-level
isolation from the interpreter alone.
