# CPython 3.12.16 coverage

The offline selection includes 417 of the 492 modules in the CPython 3.12.16
inventory. Four of the 79 modules outside the original survey now run by
default. The other 75 are grouped below by the first barrier to testing them
on Linux. A test dependency can block an entire suite even when most of its
cases use only Python.

## Offline survey

On Ubuntu 26.04 x86-64, bpython `1d2eb3b` completed 413 modules without
failures or errors. Of these, 239 passed without skips and 174 had skips,
including modules where every test was skipped. The SQLite suite used an
isolated extension to supply two integer limits from `_testcapi`.

The following four modules ran separately from that survey.

### Added to the offline selection

| Module | Passed | Skipped | Failed or errored |
|---|---:|---:|---:|
| `test_aifc` | 140 | 0 | 0 |
| `test_sunau` | 105 | 0 | 0 |
| `test_monitoring` | 66 | 0 | 0 |
| `test_io` | 618 | 26 | 0 |

The offline runner enables the CPU resource. A separate direct run of
`python -B -m unittest test.test_io` also ran the wall-time cases and
completed with 628 passes and 16 skips. Both runs used Linux x86-64. The
signal cases use real alarms and pipes.

## Outside the selection

Names omit the leading `test.` package. The groups are disjoint.

- **Platform (14).** `test__osx_support`, `test_asyncio.test_windows_events`,
  `test_asyncio.test_windows_utils`, `test_devpoll`, `test_kqueue`,
  `test_launcher`, `test_msilib`, `test_osx_env`, `test_startfile`,
  `test_winapi`, `test_winconsoleio`, `test_winreg`, `test_winsound`,
  `test_wmi`.
- **Native API or extension fixtures (8).** `test_capi`, `test_cext`,
  `test_clinic`, `test_cppext`, `test_embed`, `test_stable_abi_ctypes`,
  `test_xxlimited`, `test_xxtestfuzz`.
- **Private CPython test hooks (15).** `test__xxinterpchannels`,
  `test__xxsubinterpreters`, `test_bytes`, `test_call`, `test_compile`,
  `test_compiler_assemble`, `test_compiler_codegen`, `test_dict_version`,
  `test_dis`, `test_fileutils`, `test_getpath`, `test_import`,
  `test_peepholer`, `test_type_cache`, `test_types`. For example,
  `test_types` imports `test_import`, which imports `_testinternalcapi`.
  The bytecode helper imports compiler hooks before collecting tests.
- **CPython source or build tree (3).** `test_asdl_parser`,
  `test_peg_generator`, `test_tools`.
- **Large memory or file resources (2).** `test_bigaddrspace`,
  `test_zipfile64`.
- **Network or downloaded mapping data (10).** `test_codecmaps_cn`,
  `test_codecmaps_hk`, `test_codecmaps_jp`, `test_codecmaps_kr`,
  `test_codecmaps_tw`, `test_smtpnet`, `test_timeout`, `test_urllib2net`,
  `test_urllibnet`, `test_xmlrpc_net`.
- **Debugging, tracing or profiling support (9).** `test_dtrace`,
  `test_gdb.test_backtrace`, `test_gdb.test_cfunction`,
  `test_gdb.test_cfunction_full`, `test_gdb.test_misc`,
  `test_gdb.test_pretty_print`, `test_lltrace`, `test_perf_profiler`,
  `test_perfmaps`.
- **Tcl or Tk (7).** `test_idle`, `test_tcl`, `test_tix`, `test_tkinter`,
  `test_ttk`, `test_ttk_textonly`, `test_turtle`. The missing `_tkinter`
  module blocks Python applications as well as tests.
- **Optional package, service or device (3).** `test_math_property`
  uses Hypothesis, `test_nis` uses NIS and `test_ossaudiodev` uses OSS.
- **Crash handling and test harness (3).** `test_crashers`,
  `test_faulthandler`, `test_regrtest` exercise process failures, signals
  or CPython's own test driver. Run them in isolation.
- **Build and installation metadata (1).** `test_sysconfig` ran locally
  with 23 passes, two skips and three failures. The reported Makefile,
  `pyconfig.h` and source directory paths do not exist in this layout.

## Comparing individual cases

Run the [case comparison][cases]
to compare case IDs, status and multiplicity on both interpreters. The
curated runner supplies selected native fixtures, resources and skips.
The independent comparison runs unmodified tests without those adjustments.
A missing fixture can produce a single loader error on one side and hundreds
of unmatched case IDs on the other. Review the reasons and tracebacks before
counting runtime bugs. Neither survey measures a percentage of Python language
compatibility.

[cases]: ../CONTRIBUTING.md#differential-tests-and-benchmarks
