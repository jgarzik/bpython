#!/bin/sh
# Default release build: PGO-instrumented, trained, rebuilt.
#   tools/build.sh [out]     default out: bpython
set -e
exec "$(CDPATH="" cd -- "$(dirname -- "$0")" && pwd)/pgo.sh" "${1:-bpython}"
