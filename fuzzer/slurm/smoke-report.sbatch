#!/usr/bin/env bash
# End-to-end smoke test of the report pipeline on each target's small transition, with 60 s
# runs under runs/smoke/ (never the real runs/ layout):
#   base runs (fresh, 3 seeds) -> inherited.sh -> choose-n.py -> all five policies (1 seed)
#   -> coverage.py on the new version's coverage build.
#
#   slurm/fresh sbatch slurm/smoke-report.sbatch      (after slurm/build-report.sbatch)
#SBATCH --job-name=fredbear-smoke-report
#SBATCH --partition=interactive
#SBATCH --qos=interactive
#SBATCH --cpus-per-task=16
#SBATCH --mem=48G
#SBATCH --time=00:40:00
#SBATCH --exclude=iron-04,iron-10
#SBATCH --output=slurm-logs/%x-%j.out
set -euo pipefail
# coverage.py needs LLVM, which some iron nodes lack (iron-04, iron-10 on Dec 1).
for tool in llvm-cov-18 llvm-profdata-18; do
    command -v "$tool" >/dev/null || { echo "error: no $tool on $(hostname); resubmit with --exclude=$(hostname)" >&2; exit 1; }
done
export RUNS=runs/smoke
SECS=${SECS:-60}
POLICIES="uniform fresh transfer adaptive mix50"
TRANSITIONS="libpng:1.6.39:1.6.40 libxml2:2.14.5:2.14.6 sqlite3:3.54.0:3.54.1"
rm -rf "$RUNS" && mkdir -p "$RUNS"
echo "job $SLURM_JOB_ID on $(hostname) at $(date -Is)"

run_all() {  # run every line of $1 in parallel, output in $1.logs/<line>.log; stop if one fails
    local logs=$1.logs
    mkdir -p "$logs"
    grep -n . "$1" | xargs -d '\n' -P "$SLURM_CPUS_PER_TASK" -I{} bash -c '
        n=${1%%:*}; cmd=${1#*:}
        bash -c "$cmd" > "$2/$n.log" 2>&1 || { echo "FAIL line $n (see $2/$n.log): $cmd"; exit 255; }
    ' _ {} "$logs"
}

for tr in $TRANSITIONS; do IFS=: read -r t old new <<< "$tr"
    scripts/tasks.sh base "$t" "$old" "$SECS" "1 2 3"
done > "$RUNS/base.txt"
run_all "$RUNS/base.txt"
echo "base runs done at $(date -Is)"

: > "$RUNS/main.txt"
for tr in $TRANSITIONS; do IFS=: read -r t old new <<< "$tr"
    scripts/inherited.sh "$t" "$old"
    scripts/choose-n.py "$RUNS/$t/base-$old"-{1,2,3}/batches.jsonl | tee "$RUNS/$t/choose-n.txt"
    n=$(tail -1 "$RUNS/$t/choose-n.txt" | cut -d= -f2)
    CAP_N=$n scripts/tasks.sh main "$t" "$old" "$new" "$RUNS/$t/main" "$SECS" "1" $POLICIES >> "$RUNS/main.txt"
done
run_all "$RUNS/main.txt"
echo "main trials done at $(date -Is)"

for tr in $TRANSITIONS; do IFS=: read -r t old new <<< "$tr"
    scripts/coverage.py --replay "targets/$t/build/$new-cov/replay" --inherited "$RUNS/$t/inherited-$old.paths" \
        --out "$RUNS/$t/main/coverage-llvm.csv" --times "0,$SECS" "$RUNS/$t/main"/*-*/
    echo "== $t $old -> $new"
    for d in "$RUNS/$t/main"/*-*/; do
        echo "$(basename "$d"): edges $(sed -n 2p "$d/coverage.csv" | cut -d, -f4) -> $(tail -1 "$d/coverage.csv" | cut -d, -f4)," \
            "execs $(tail -1 "$d/coverage.csv" | cut -d, -f2), new inputs $(ls "$d/new" | wc -l)," \
            "followed $(tail -1 "$d/batches.jsonl" | python3 -c 'import json,sys; b=json.load(sys.stdin); print(b["followed"] or "-", b["post_t"])')"
    done
    scripts/analyze.py "$RUNS/$t/main" --t "$SECS"
done
echo "smoke test passed at $(date -Is)"
