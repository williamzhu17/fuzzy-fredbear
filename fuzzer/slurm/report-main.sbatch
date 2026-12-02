#!/usr/bin/env bash
# Main trials for one transition (docs/REPORT-PLAN.md). Score them afterwards with
# slurm/report-score.sbatch (it needs LLVM, which not every node has).
#
#   slurm/fresh sbatch -J main-sqlite3-small --dependency=afterok:<base job> \
#       slurm/report-main.sbatch sqlite3 3.54.0 3.54.1 small
#
# Steps: inherited corpus (scripts/inherited.sh), N (scripts/choose-n.py, from this old version's
# base runs), 4 policies x 5 seeds x 15 min (seeds outer, so with 4 CPUs every wave is one seed of
# every policy).
# -> runs/<target>/<label>/<policy>-<seed>/, tasks.txt, choose-n.txt.
# Safe to resubmit: finished trials (with time.txt) are kept, unfinished ones moved aside.
#SBATCH --job-name=fredbear-main
#SBATCH --partition=interactive
#SBATCH --qos=interactive
#SBATCH --cpus-per-task=4
#SBATCH --mem=15G
#SBATCH --time=01:50:00
#SBATCH --output=slurm-logs/%x-%j.out
set -euo pipefail
T=${1:?usage: report-main.sbatch <target> <old> <new> <label>}
OLD=${2:?}; NEW=${3:?}; LABEL=${4:?}
SECS=${SECS:-900}
SEEDS=${SEEDS:-"1 2 3 4 5"}
POLICIES="fresh transfer adaptive mix50"
ROOT=runs/$T/$LABEL
echo "job $SLURM_JOB_ID on $(hostname) at $(date -Is): $T $OLD -> $NEW ($LABEL)"
mkdir -p "$ROOT" "$ROOT/.failed"

[ -f "runs/$T/inherited-$OLD.names" ] || scripts/inherited.sh "$T" "$OLD"
scripts/choose-n.py "runs/$T/base-$OLD"-{1,2,3}/batches.jsonl > "$ROOT/choose-n.txt"
cat "$ROOT/choose-n.txt"
N=$(tail -1 "$ROOT/choose-n.txt" | cut -d= -f2)

ALL=$ROOT/tasks.txt
CAP_N=$N scripts/tasks.sh main "$T" "$OLD" "$NEW" "$ROOT" "$SECS" "$SEEDS" $POLICIES > "$ALL"
TODO=$(mktemp)
while read -r line; do
    out=$(awk '{print $2}' <<< "$line")
    if [ -f "$out/time.txt" ]; then continue; fi
    [ -e "$out" ] && mv "$out" "$ROOT/.failed/$(basename "$out").$(date +%s)" && echo "moved aside incomplete $out"
    echo "$line" >> "$TODO"
done < "$ALL"
echo "$(wc -l < "$TODO") of $(wc -l < "$ALL") trials to run (N = $N)"
[ -s "$TODO" ] && bash slurm/pack.sbatch "$TODO"

missing=0
while read -r line; do
    out=$(awk '{print $2}' <<< "$line")
    [ -f "$out/time.txt" ] || { echo "missing: $out"; missing=1; }
done < "$ALL"
[ $missing -eq 0 ] || { echo "error: some trials did not finish" >&2; exit 1; }
echo "trials $T $OLD -> $NEW complete at $(date -Is)"
