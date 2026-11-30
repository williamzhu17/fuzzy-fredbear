#!/usr/bin/env bash
# One CI-style release chain for the stopping study, all steps in one job, lineages in parallel.
#   slurm/fresh sbatch -c <lineages> slurm/stop/chain.sbatch <root> <nsteps> <chain-step.py args...>
# Run from fuzzer/. The chains of docs/RESULTS-STOPPING.md ("Started, not yet evaluated"), built first with
# slurm/stop/build.sbatch, then slurm/stop/rebuild.sbatch:
#   slurm/fresh sbatch -c 6 -J chain-png-a slurm/stop/chain.sbatch runs/seeds/stop/png-a 5 --base 1.6.39 \
#     --versions 1.6.40,1.6.41,1.6.42,1.6.43,1.6.44 --prior 1:5000 --lineages 6 --secs 900 --target png --arms ts --bin fredbear-stop
#   slurm/fresh sbatch -c 6 -J chain-png-b slurm/stop/chain.sbatch runs/seeds/stop/png-b 6 --base 1.6.45 \
#     --versions 1.6.46,1.6.47,1.6.48,1.6.49,1.6.50,1.6.51 --prior 1:5000 --lineages 6 --secs 900 --target png --arms ts --bin fredbear-stop
#   slurm/fresh sbatch -c 6 -J chain-tiff slurm/stop/chain.sbatch runs/seeds/stop/tiff 4 --base 4.5.1 \
#     --versions 4.6.0,4.7.0,4.7.1,4.7.2 --prior 1:5000 --lineages 6 --secs 900 --target tiff --arms ts --bin fredbear-stop \
#     --extra "--recover --timeout-ms 1000 --mem-limit-mb 3584"
# (libtiff step 0 ran at --mem-limit-mb 2560; steps 1-3 at 3584. Exclude the overloaded rye nodes.)
# Step k's trials start only after step k-1's finished (they inherit its finds).
#SBATCH -J fredbear-chain -p normal --mem=32G -t 03:00:00
#SBATCH -o slurm-logs/%x-%j.out
set -uo pipefail
ROOT=$1; N=$2; shift 2
for ((k = 0; k < N; k++)); do
    if [ -e "$ROOT/s$k/done" ]; then echo "step $k already done"; continue; fi
    python3 scripts/chain-step.py $k --root "$ROOT" "$@" || exit 1
    echo "step $k start $(date -Is)"
    grep -vE '^[[:space:]]*(#|$)' "$ROOT/s$k/tasks.txt" | tr '\n' '\0' |
        xargs -0 -P "$SLURM_CPUS_PER_TASK" -I{} bash -c '{} > /dev/null 2>&1 || echo "FAIL: {}"'
    touch "$ROOT/s$k/done"
    echo "step $k done $(date -Is)"
done
