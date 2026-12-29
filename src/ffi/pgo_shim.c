// Flush the LLVM PGO profile before std.sys.Process.exit ends the
// process. Weak: a no-op when the binary was not built with
// --pgo=generate.
extern int __llvm_profile_write_file(void) __attribute__((weak));

int bp_pgo_write(void) {
    return __llvm_profile_write_file ? __llvm_profile_write_file() : 0;
}
