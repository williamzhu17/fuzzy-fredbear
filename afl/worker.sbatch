#!/usr/bin/env bash
# Data-collection workers (docs/PLAN-AFL.md, step 4): one job runs $WORKERS workers, each looping
# "claim the next ready node (afl/tree.py next), run it (afl/campaign.sh)" until no node is left.
#
#   afl/slurm/fresh sbatch afl/worker.sbatch                                  (from the repo root; up to 4 at once)
#   NEXT_ARGS="--max-depth 1 --lineages 1" afl/slurm/fresh sbatch afl/worker.sbatch    stage A only
#
# 4 CPUs and 15600 MB: 4 campaigns at ~3.9 GB each. --mem=16G would exceed the 4000 MB-per-CPU cap and silently add
# a 5th CPU, and 4 such jobs would then pass the interactive partition's 16-CPU limit.
#SBATCH -J afl-worker -p interactive -q interactive -c 4 --mem=15600M -t 1-00:00:00
#SBATCH -o afl/slurm-logs/%x-%j.out
set -uo pipefail
WORKERS=${WORKERS:-4}
NEXT_ARGS=${NEXT_ARGS:-}
PY=$PWD/.venv/bin/python
# Run a private copy of campaign.sh. Bash reads a script as it runs, and replacing the file on NFS gives running
# copies on other hosts "Stale file handle" (it killed 9 campaigns on Nov 30). Edits take effect in new jobs only.
# The copy sits in afl/ (campaign.sh finds the repo root from its own path) and is never modified, so it is safe.
CAMPAIGN=$PWD/afl/.campaign-${SLURM_JOB_ID:-$$}.sh
cp afl/campaign.sh "$CAMPAIGN"
trap 'rm -f "$CAMPAIGN"' EXIT
echo "worker job ${SLURM_JOB_ID:-} on $(hostname), $WORKERS workers, next args '$NEXT_ARGS', $(date -Is)"
worker() {
    local spec rc
    while :; do
        spec=$($PY afl/tree.py next --job "${SLURM_JOB_ID:-}" $NEXT_ARGS); rc=$?
        case $rc in
            0) bash "$CAMPAIGN" $spec ;;
            2) sleep 60 ;;                       # nothing ready yet: parents still running
            *) echo "worker $1: nothing left, $(date -Is)"; return ;;
        esac
    done
}
for w in $(seq 1 "$WORKERS"); do worker "$w" & sleep 2; done
wait
echo "job done $(date -Is)"
