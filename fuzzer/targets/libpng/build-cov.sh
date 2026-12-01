#!/usr/bin/env bash
# Build one libpng version for independent coverage measurement (as FuzzBench does): the library
# and the same OSS-Fuzz harness, compiled with Clang source-based coverage and linked with
# ../replay_main.c instead of the fuzzer. Same configuration as build.sh.
#
#   ./build-cov.sh 1.6.40      -> build/1.6.40-cov/replay
#
# Score a set of inputs with scripts/coverage.py.
set -euo pipefail

VERSION=${1:?usage: build-cov.sh <version, e.g. 1.6.40>}
HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$HERE/repo
OUT=$HERE/build/$VERSION-cov

[ -d "$REPO" ] || git clone -q https://github.com/pnggroup/libpng.git "$REPO"
git -C "$REPO" rev-parse -q --verify "refs/tags/v$VERSION" >/dev/null || { echo "no tag v$VERSION" >&2; exit 1; }
rm -rf "$OUT"
mkdir -p "$OUT/src" "$OUT/obj"
git -C "$REPO" archive "v$VERSION" | tar -x -C "$OUT/src"
(
    cd "$OUT/src"
    sed -e "s/option STDIO/option STDIO disabled/" \
        -e "s/option WRITE enables WRITE_INT_FUNCTIONS/option WRITE disabled/" \
        scripts/pnglibconf.dfa > scripts/pnglibconf.dfa.tmp
    mv scripts/pnglibconf.dfa.tmp scripts/pnglibconf.dfa
    make -s -f scripts/pnglibconf.mak AWK=awk CPP="clang -E" pnglibconf.h 2>/dev/null
)
FLAGS="-O1 -g -fprofile-instr-generate -fcoverage-mapping -DPNG_ARM_NEON_OPT=0 -DPNG_INTEL_SSE_OPT=0 -include math.h -I$OUT/src"
for f in "$OUT"/src/png*.c; do
    case "$(basename "$f")" in pngtest.c | pnglibconf.c) continue ;; esac
    clang $FLAGS -c "$f" -o "$OUT/obj/$(basename "$f" .c).o"
done
clang++ $FLAGS -std=c++11 -c "$OUT/src/contrib/oss-fuzz/libpng_read_fuzzer.cc" -o "$OUT/obj/harness.o"
clang -O1 -g -fprofile-instr-generate -fcoverage-mapping -c "$HERE/../replay_main.c" -o "$OUT/obj/replay_main.o"
# Link through clang++ with GCC 13's toolchain: on FarmShare clang picks GCC 14, whose libstdc++
# is not installed (docs/SLURM.md has the same problem for the headers).
clang++ --gcc-install-dir=/usr/lib/gcc/x86_64-linux-gnu/13 -fprofile-instr-generate "$OUT"/obj/*.o -lz -lm -o "$OUT/replay"
echo "built $OUT/replay"
