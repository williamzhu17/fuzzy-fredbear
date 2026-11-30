#!/usr/bin/env bash
# Full rebuild of every chain release whose libharness.a predates the current shim (no fredbear-stop
# after build.sbatch). Existing fredbear / fredbear-next are restored afterwards; only fredbear-stop is new.
#SBATCH -J fredbear-build -p normal -c 8 --mem=16G -t 01:00:00
#SBATCH -o slurm-logs/%x-%j.out
set -uo pipefail
export PATH=$HOME/.cargo/bin:$PATH
export CPLUS_INCLUDE_PATH=/usr/include/c++/13:/usr/include/x86_64-linux-gnu/c++/13
export LIBRARY_PATH=/usr/lib/gcc/x86_64-linux-gnu/13
T=$(mktemp -d)
for lv in libpng/1.6.40 libpng/1.6.41 libpng/1.6.42 libpng/1.6.43 libpng/1.6.44 libpng/1.6.46 libpng/1.6.47 \
          libpng/1.6.48 libpng/1.6.49 libpng/1.6.50 libpng/1.6.51 libtiff/4.6.0 libtiff/4.7.0 libtiff/4.7.1 libtiff/4.7.2; do
    lib=${lv%/*}; v=${lv#*/}; B=targets/$lib/build/$v
    [ -e $B/fredbear-stop ] && continue
    for f in fredbear fredbear-next; do [ -e $B/$f ] && cp -p $B/$f $T/$lib-$v-$f; done
    ./targets/$lib/build.sh $v > slurm-logs/build-$lib-$v.log 2>&1 && cp $B/fredbear $B/fredbear-stop && echo "ok $lib $v" || echo "FAIL $lib $v"
    for f in fredbear fredbear-next; do [ -e $T/$lib-$v-$f ] && cp -p $T/$lib-$v-$f $B/$f; done
done
