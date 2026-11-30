#!/usr/bin/env bash
# Build the releases of the stopping chains (docs/RESULTS-STOPPING.md, "Started, not yet evaluated"). Run from fuzzer/.
# Every release gets build/<v>/fredbear-stop, linked from the same fuzzer source, so all steps of a
# chain run the same fuzzer. Existing builds are only relinked (their fredbear binaries are kept).
# Sequential: each link reuses the shared target/release/fredbear.
#SBATCH -J fredbear-build -p normal -c 8 --mem=16G -t 01:30:00
#SBATCH -o slurm-logs/%x-%j.out
set -uo pipefail
export PATH=$HOME/.cargo/bin:$PATH
export CPLUS_INCLUDE_PATH=/usr/include/c++/13:/usr/include/x86_64-linux-gnu/c++/13
export LIBRARY_PATH=/usr/lib/gcc/x86_64-linux-gnu/13
one() {  # <lib> <version>
    local B=targets/$1/build/$2
    if [ ! -e $B/libharness.a ]; then
        ./targets/$1/build.sh $2 > slurm-logs/build-$1-$2.log 2>&1 || { echo "FAIL build $1 $2"; return; }
    fi
    FREDBEAR_HARNESS=$PWD/$B/libharness.a cargo build --release >> slurm-logs/build-$1-$2.log 2>&1 &&
        cp target/release/fredbear $B/fredbear-stop && echo "ok $1 $2" || echo "FAIL link $1 $2"
}
for v in 1.6.40 1.6.41 1.6.42 1.6.43 1.6.44 1.6.46 1.6.47 1.6.48 1.6.49 1.6.50 1.6.51; do one libpng $v; done
for v in 4.6.0 4.7.0 4.7.1 4.7.2; do one libtiff $v; done
