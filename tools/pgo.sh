#!/bin/sh
# Build a PGO release binary.
#
#   tools/pgo.sh [out]     default out: bpython
#
# Stage 1: instrumented build (--pgo=generate). Stage 2: train on a
# corpus outside tools/bench.py's scoring set (stdlib exercises +
# the pyperf subset), which flushes the profile at exit via
# bp_pgo_write. Stage 3: rebuild with --pgo=use=<merged profdata>.
set -e
OUT=${1:-bpython}
ROOT=$(CDPATH="" cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT"
WORK=$(mktemp -d)
# The instrumented binary must sit next to stdlib/ to find it.
GEN="$ROOT/.pgo-gen"
trap 'rm -rf "$WORK" "$GEN"' EXIT
export LLVM_PROFILE_FILE="$WORK/default.profraw"
nice blood build --release --pgo="generate=$WORK" -o "$GEN"
nice "$GEN" -c "
import json, math, decimal, re, collections, itertools, hashlib
json.dumps({'a': [1, 2.5, 'x'] * 100})
math.sin(1.5); decimal.Decimal('1.5') * 2
re.match(r'\d+', '42'); list(itertools.islice(iter(range(1000)), 10))
hashlib.sha256(b'x' * 1000).hexdigest()
print('train')
"
if [ -d venv ]; then
    nice pyperformance run -p "$GEN" -o "$WORK/train.json" \
        --affinity 0 -b pidigits,spectral_norm,nbody,richards,fannkuch \
        --fast >/dev/null 2>&1 || true
fi
nice llvm-profdata merge -output="$WORK/merged.profdata" "$WORK"/*.profraw
nice blood build --release --pgo="use=$WORK/merged.profdata" -o "$OUT"
echo "pgo: built $OUT"
