#!/usr/bin/env bash
# Score one transition's main trials: independent branch coverage, then the analysis.
#
#   slurm/fresh sbatch -J score-sqlite3-small --dependency=afterok:<main job> \
#       slurm/report-score.sbatch sqlite3 3.54.0 3.54.1 small
#
# -> runs/<target>/<label>/coverage-llvm.csv and analysis.txt. Needs llvm-cov-18 and
# llvm-profdata-18, found on Dec 1 only on iron-01, 07, 08, 09 and 12 (not on 04, 10, 11; the
# others were busy and not checked), hence the --exclude list.
#SBATCH --job-name=fredbear-score
#SBATCH --partition=interactive
#SBATCH --qos=interactive
#SBATCH --cpus-per-task=4
#SBATCH --mem=15G
#SBATCH --time=00:45:00
#SBATCH --exclude=iron-02,iron-03,iron-04,iron-05,iron-06,iron-10,iron-11,iron-13,iron-14,iron-15
#SBATCH --output=slurm-logs/%x-%j.out
set -euo pipefail
T=${1:?usage: report-score.sbatch <target> <old> <new> <label>}
OLD=${2:?}; NEW=${3:?}; LABEL=${4:?}
SECS=${SECS:-900}
ROOT=runs/$T/$LABEL
for tool in llvm-cov-18 llvm-profdata-18; do
    command -v "$tool" >/dev/null || { echo "error: no $tool on $(hostname)" >&2; exit 1; }
done
echo "job $SLURM_JOB_ID on $(hostname) at $(date -Is): scoring $ROOT"
scripts/coverage.py --replay "targets/$T/build/$NEW-cov/replay" --inherited "runs/$T/inherited-$OLD.paths" \
    --out "$ROOT/coverage-llvm.csv" --times "0,60,300,600,$SECS" "$ROOT"/*-*/
scripts/analyze.py "$ROOT" --t "$SECS" | tee "$ROOT/analysis.txt"
echo "transition $T $OLD -> $NEW scored at $(date -Is)"
