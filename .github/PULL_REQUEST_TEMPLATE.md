## Summary

<!-- Describe what changed, why, and any notable design details or edge cases. -->

## Verification

- [ ] `python3.12 tools/gen.py --check` passes
- [ ] `blood check` passes
- [ ] `blood test` passes
- [ ] `blood build --release -o bpython` succeeds
- [ ] `python3.12 tools/difftest.py` passes with 0 regressions (`tests/passing.txt` updated if new tests pass)
- [ ] Pure safe Blood only (no FFI, no `std.Unsafe`)
- [ ] Documentation updated where behavior changed
