#!/usr/bin/env bash
# One node of the data-collection tree (docs/PLAN-AFL.md, step 4), from the repo root:
#
#   afl/campaign.sh <lib> <lineage> <node>       e.g. afl/campaign.sh libpng 1 r-05
#
# Makes the input corpus (the seeds for the root, else the parent's cut via afl/tree.py cut), runs one 30-minute
# afl-fuzz in node-local $TMPDIR, rebuilds the exact curve (afl/curves.py), and packs the result into
# data/afl/<lib>/L<lineage>/<node>/ (afl/pack.py; meta.json last, which marks the node done). The node must already be
# claimed (afl/tree.py next). On failure, the claim gets a `failed` file and the node is not retried.
set -uo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
cd "$ROOT"
PY=$ROOT/.venv/bin/python
AFL=${AFL:-$HOME/cs238/tools/AFLplusplus}
eval "$($PY afl/tree.py spec "$1" "$2" "$3")"
L=$(mktemp -d "${TMPDIR:-/tmp}/afl.XXXXXX")
trap 'rm -rf "$L"' EXIT
# On failure: mark the claim failed (not retried until released), and keep AFL++'s output if fuzzing finished, in
# afl/work/failed/<lib>.L<lineage>.<node>/, so a later step (curve, pack) can be redone by hand.
fail() {
    echo "$*" > "$CLAIM/failed"
    [ -f "$L/afl.log" ] && tail -c 4000 "$L/afl.log" > "$CLAIM/afl.log.tail"
    if [ -f "$L/out/default/fuzzer_stats" ]; then
        K=$ROOT/afl/work/failed/$(basename "$CLAIM"); rm -rf "$K"; mkdir -p "$K" && cp -rp "$L/out/default/." "$K/"
    fi
    echo "FAIL $LIB L$LINEAGE $NODE: $*"; exit 1
}

if [ -z "$PARENT" ]; then
    IN=$SEEDS
else
    $PY afl/tree.py cut "$LIB" "$LINEAGE" "$NODE" "$L/in" > /dev/null || fail "cut failed"
    IN=$L/in
fi
CORPUS_IN=$(ls "$IN" | wc -l)
START=$(date -Is)
AFL_NO_UI=1 AFL_SKIP_CPUFREQ=1 AFL_I_DONT_CARE_ABOUT_MISSING_CRASHES=1 AFL_NO_AFFINITY=1 AFL_IGNORE_SEED_PROBLEMS=1 \
AFL_TMPDIR=$L "$AFL/afl-fuzz" -i "$IN" -o "$L/out" -x "$DICT" -m "$MEM" -t "$TIMEOUT" -s "$SEED" -V "$SECS" \
    -- "$BIN" > "$L/afl.log" 2>&1
RC=$?
END=$(date -Is)
O=$L/out/default
cp "$L/afl.log" "$O/afl.log" 2>/dev/null
[ -f "$O/fuzzer_stats" ] || fail "afl-fuzz exit $RC, no fuzzer_stats"
# Inputs skipped at start-up (AFL_IGNORE_SEED_PROBLEMS): warnings before the first queue cycle.
SKIPPED=$(sed '/Entering queue cycle 1/q' "$O/afl.log" | grep -cE 'WARNING.*(timeout|crash|skipping)')
AFL=$AFL $PY afl/curves.py "$O" > /dev/null || fail "curves.py failed"
rm -rf "$DEST.tmp"
$PY afl/pack.py "$O" "$DEST.tmp" lib="$LIB" lineage="$LINEAGE" node="$NODE" depth="$DEPTH" version="$VERSION" \
    parent="$PARENT" cut_min="$CUT" seed="$SEED" secs="$SECS" timeout_ms="$TIMEOUT" mem_mb="$MEM" \
    corpus_in="$CORPUS_IN" seeds_skipped="$SKIPPED" afl_exit="$RC" aflpp="$(git -C "$AFL" describe --tags)" \
    host="$(hostname)" slurm_job="${SLURM_JOB_ID:-}" start="$START" end="$END" > /dev/null || fail "pack failed"
rm -rf "$DEST"
mv "$DEST.tmp" "$DEST"
rm -rf "$CLAIM"
echo "done $LIB L$LINEAGE $NODE ($VERSION): in $CORPUS_IN, $(grep -E '^(edges_found|execs_per_sec)' "$O/fuzzer_stats" | tr -s ' ' | tr '\n' ' ')"
