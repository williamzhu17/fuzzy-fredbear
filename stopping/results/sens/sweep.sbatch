#!/usr/bin/env bash
# Sensitivity sweep of the stopping evaluation; run from stopping/.
#SBATCH -J stop-sens -p normal -c 10 --mem=40G -t 04:00:00
#SBATCH -o results/sens/%x-%j.out
set -uo pipefail
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
grep -v '^#' results/sens/tasks.txt | tr '\n' '\0' |
    xargs -0 -P 10 -I{} bash -c 'n=$(echo "{}" | grep -o "sens/[^ ]*" | cut -d/ -f2); {} > results/sens/$n.log 2>&1 && echo "ok $n" || echo "FAIL $n"'
