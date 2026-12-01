#!/usr/bin/env bash
# Build AFL++ (pinned tag) with LLVM mode against the system clang 18, then a 30 s smoke run.
#   afl/slurm/fresh sbatch afl/build-aflpp.sbatch        (from the repo root)
#SBATCH -J aflpp-build -p interactive -q interactive -c 8 --mem=16G -t 00:40:00
#SBATCH -o afl/slurm-logs/%x-%j.out
set -euo pipefail
TAG=v5.03c
AFL=${AFL:-$HOME/cs238/tools/AFLplusplus}
export CPLUS_INCLUDE_PATH=/usr/include/c++/13:/usr/include/x86_64-linux-gnu/c++/13
export LIBRARY_PATH=/usr/lib/gcc/x86_64-linux-gnu/13
[ -d "$AFL" ] || git clone -q https://github.com/AFLplusplus/AFLplusplus.git "$AFL"
cd "$AFL"
git checkout -q "$TAG"
echo "AFL++ $TAG $(git rev-parse HEAD) on $(hostname)"
export LLVM_CONFIG=llvm-config-18 CC=clang CXX=clang++
make -j8 all NO_PYTHON=1 NO_NYX=1 > build.log 2>&1 || { tail -40 build.log; exit 1; }
make -C utils/aflpp_driver >> build.log 2>&1 || { tail -20 build.log; exit 1; }
ls -l afl-fuzz afl-clang-fast afl-clang-fast++ libAFLDriver.a afl-showmap afl-cmin
# Smoke: instrumented test program, 30 s
T=$(mktemp -d)
./afl-clang-fast test-instr.c -o "$T/test-instr" 2>&1 | tail -2
mkdir "$T/in"; echo hello > "$T/in/a"
AFL_NO_UI=1 AFL_SKIP_CPUFREQ=1 AFL_I_DONT_CARE_ABOUT_MISSING_CRASHES=1 \
    ./afl-fuzz -i "$T/in" -o "$T/out" -V 30 -s 1 -- "$T/test-instr" > "$T/fuzz.log" 2>&1 || tail -20 "$T/fuzz.log"
tail -3 "$T/out/default/plot_data"; grep -E "execs_per_sec|edges_found|corpus_count" "$T/out/default/fuzzer_stats"
