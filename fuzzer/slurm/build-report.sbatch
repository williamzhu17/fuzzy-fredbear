#!/usr/bin/env bash
# Build every fuzzer and coverage binary the report's runs need (docs/REPORT-PLAN.md):
# the old and new version of each of the six transitions, and a coverage build of each new one.
#
#   mkdir -p slurm-logs && slurm/fresh sbatch slurm/build-report.sbatch
#
# Builds run one after another: each build.sh relinks the shared target/release/fredbear.
#SBATCH --job-name=fredbear-build-report
#SBATCH --partition=interactive
#SBATCH --qos=interactive
#SBATCH --cpus-per-task=8
#SBATCH --mem=16G
#SBATCH --time=01:30:00
#SBATCH --exclude=iron-04,iron-10
#SBATCH --output=slurm-logs/%x-%j.out
set -euo pipefail
export PATH=$HOME/.cargo/bin:$PATH
export CPLUS_INCLUDE_PATH=/usr/include/c++/13:/usr/include/x86_64-linux-gnu/c++/13
for tool in clang llvm-cov-18 llvm-profdata-18 tclsh; do
    command -v "$tool" >/dev/null || { echo "error: no $tool on $(hostname)" >&2; exit 1; }
done
echo "job $SLURM_JOB_ID on $(hostname) at $(date -Is)"
cargo build --release

for v in 1.6.39 1.6.40 1.6.46 1.6.47; do targets/libpng/build.sh "$v"; done
for v in 1.6.40 1.6.47; do targets/libpng/build-cov.sh "$v"; done
for v in 2.14.5 2.14.6 2.15.0; do targets/libxml2/build.sh "$v"; done
for v in 2.14.6 2.15.0; do targets/libxml2/build-cov.sh "$v"; done
for v in 3.53.0 3.54.0 3.54.1; do targets/sqlite3/build.sh "$v"; done
for v in 3.54.0 3.54.1; do targets/sqlite3/build-cov.sh "$v"; done
echo "all built at $(date -Is)"
