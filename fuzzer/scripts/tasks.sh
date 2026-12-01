#!/usr/bin/env bash
# Print one fredbear command per line for the report's runs (docs/REPORT-PLAN.md), for
# slurm/pack.sbatch. Run from fuzzer/. Targets: libpng, libxml2, sqlite3.
#
# Base runs on the old version: `fresh` from the build's seeds, one per seed, full output kept.
#   scripts/tasks.sh base <target> <version> <secs> <seeds, e.g. "1 2 3">
#   -> runs/<target>/base-<version>-<seed>/
#
# Main trials on the new version, from the old version's base runs (needs
# runs/<target>/base-<old>-{1,2,3} and runs/<target>/inherited-<old>.names from
# scripts/inherited.sh <target> <old>). Seeds are the outer loop, so every wave mixes all policies.
#   CAP_N=<N from scripts/choose-n.py> scripts/tasks.sh main <target> <old> <new> <out root> \
#       <secs> <seeds, e.g. "1 2 3 4 5"> <policies...>
#   -> <out root>/<policy>-<seed>/ (through scripts/run-trial.sh)
#
# Every run of a target uses the same dictionary: png-plus.dict, xml.dict or sql.dict.
# RUNS (default runs) moves everything under another root, e.g. RUNS=runs/smoke for tests.
set -euo pipefail
RUNS=${RUNS:-runs}

dict_for() {
    case $1 in
        libpng) echo png-plus.dict ;;
        libxml2) echo xml.dict ;;
        sqlite3) echo sql.dict ;;
        *) echo "error: unknown target $1 (libpng, libxml2, sqlite3)" >&2; exit 1 ;;
    esac
}

need_build() {
    [ -x "$1/fredbear" ] || { echo "error: no $1/fredbear; build it first" >&2; exit 1; }
}

MODE=${1:?usage: see the header of $0}
shift
case $MODE in
base)
    [ $# -eq 4 ] || { echo "usage: $0 base <target> <version> <secs> <seeds>" >&2; exit 1; }
    T=$1 V=$2 SECS=$3 SEEDS=$4
    D=$(dict_for "$T")
    B=targets/$T/build/$V
    need_build "$B"
    for s in $SEEDS; do
        echo "$B/fredbear --target harness --policy fresh --corpus $B/seeds --dict $B/$D --secs $SECS --seed $s --out $RUNS/$T/base-$V-$s"
    done
    ;;
main)
    [ $# -ge 7 ] || { echo "usage: CAP_N=<N> $0 main <target> <old> <new> <out root> <secs> <seeds> <policies...>" >&2; exit 1; }
    : "${CAP_N:?set CAP_N to the N that scripts/choose-n.py printed for this target}"
    T=$1 OLD=$2 NEW=$3 ROOT=$4 SECS=$5 SEEDS=$6
    shift 6
    D=$(dict_for "$T")
    B=targets/$T/build/$NEW
    R=$RUNS/$T/base-$OLD
    need_build "$B"
    NAMES=$RUNS/$T/inherited-$OLD.names
    [ -f "$NAMES" ] || { echo "error: no $NAMES; run RUNS=$RUNS scripts/inherited.sh $T $OLD" >&2; exit 1; }
    for s in $SEEDS; do for pol in "$@"; do
        echo "scripts/run-trial.sh $ROOT/$pol-$s $NAMES $B/fredbear --target harness --policy $pol --cap-n $CAP_N --base-log $R-1/batches.jsonl $R-2/batches.jsonl $R-3/batches.jsonl --corpus $R-1/queue $R-2/queue $R-3/queue --dict $B/$D --secs $SECS --seed $s"
    done; done
    ;;
*)
    echo "error: mode must be base or main" >&2
    exit 1
    ;;
esac
