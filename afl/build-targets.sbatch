#!/usr/bin/env bash
# Build the AFL++ binaries for the pilot (afl/build-target.sh), from the repo root.
#SBATCH -J afl-targets -p interactive -q interactive -c 8 --mem=16G -t 00:40:00
#SBATCH -o afl/slurm-logs/%x-%j.out
set -uo pipefail
export CPLUS_INCLUDE_PATH=/usr/include/c++/13:/usr/include/x86_64-linux-gnu/c++/13
export LIBRARY_PATH=/usr/lib/gcc/x86_64-linux-gnu/13
for lv in ${TARGETS:-libpng/1.6.46 libpng/1.6.47 libxml2/2.15.0 libxml2/2.15.1 libtiff/4.6.0 libtiff/4.7.0}; do
    afl/build-target.sh ${lv%/*} ${lv#*/} > afl/slurm-logs/build-${lv%/*}-${lv#*/}.log 2>&1 && tail -1 afl/slurm-logs/build-${lv%/*}-${lv#*/}.log || { echo "FAIL $lv"; tail -5 afl/slurm-logs/build-${lv%/*}-${lv#*/}.log; }
done
