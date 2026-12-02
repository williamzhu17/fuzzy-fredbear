#!/usr/bin/env bash
# Base runs for one old version (docs/REPORT-PLAN.md): 3 x `fresh` from seeds, in parallel.
#
#   slurm/fresh sbatch -J base-sqlite3-3.53.0 slurm/report-base.sbatch sqlite3 3.53.0 [secs]
#
# -> runs/<target>/base-<version>-{1,2,3}/. Safe to resubmit: a run whose coverage.csv already
# reaches <secs> is kept; any other run directory is moved aside to runs/<target>/.failed/ and
# started again.
#SBATCH --job-name=fredbear-base
#SBATCH --partition=interactive
#SBATCH --qos=interactive
#SBATCH --cpus-per-task=3
#SBATCH --mem=11G
#SBATCH --time=01:20:00
#SBATCH --output=slurm-logs/%x-%j.out
set -euo pipefail
T=${1:?usage: report-base.sbatch <target> <version> [secs]}
V=${2:?usage: report-base.sbatch <target> <version> [secs]}
SECS=${3:-3600}
echo "job $SLURM_JOB_ID on $(hostname) at $(date -Is): base runs $T $V, $SECS s"
mkdir -p "runs/$T/.failed"

done_run() {  # the last coverage.csv row has t >= SECS - 1
    [ -f "$1/coverage.csv" ] && awk -F, -v s="$SECS" 'END { exit !($1 + 0 >= s - 1) }' "$1/coverage.csv"
}

TASKS=$(mktemp)
for s in 1 2 3; do
    d=runs/$T/base-$V-$s
    if done_run "$d"; then echo "keep $d (complete)"; continue; fi
    [ -e "$d" ] && mv "$d" "runs/$T/.failed/base-$V-$s.$(date +%s)" && echo "moved aside incomplete $d"
    scripts/tasks.sh base "$T" "$V" "$SECS" "$s" >> "$TASKS"
done
if [ -s "$TASKS" ]; then
    bash slurm/pack.sbatch "$TASKS"
fi
for s in 1 2 3; do
    done_run "runs/$T/base-$V-$s" || { echo "error: runs/$T/base-$V-$s is incomplete" >&2; exit 1; }
done
echo "base runs $T $V complete at $(date -Is)"
