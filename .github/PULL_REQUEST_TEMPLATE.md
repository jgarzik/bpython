## Summary

<!-- Describe what changed, why, and any notable design details or edge cases. -->

## Verification

- [ ] `python3.12 tools/gen.py --check` (and all other `tools/gen_*.py --check`) pass
- [ ] `cc -std=c11 -Wall -Wextra -Wpedantic -Werror -fsyntax-only src/ffi/*.c` passes
- [ ] `blood check` passes
- [ ] `blood lint` passes (0 warnings)
- [ ] `blood test` passes
- [ ] `blood build --release -o bpython` succeeds
- [ ] `python3.12 tools/difftest.py` passes with 0 regressions (`tests/passing.txt` updated if new tests pass)
- [ ] Core runtime/compiler in safe Blood (no `std.Unsafe`); any C11 FFI shim isolated in `src/ffi/`
- [ ] Documentation updated where behavior changed
