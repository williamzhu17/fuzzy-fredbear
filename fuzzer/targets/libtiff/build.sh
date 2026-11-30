#!/usr/bin/env bash
# Build one libtiff version into a fuzzer binary with SanitizerCoverage (or, with COV=1, a
# source-coverage replay binary for scripts/coverage.py).
#
#   ./build.sh 4.6.0          -> build/4.6.0/: fredbear, tiff.dict, seeds/
#   COV=1 ./build.sh 4.7.0    -> build/4.7.0-cov/replay
#
# Harness: the tag's own contrib/oss-fuzz/tiff_read_rgba_fuzzer.cc (OSS-Fuzz's main libtiff
# target), unchanged from 4.5.1 to 4.7.0. Differences from OSS-Fuzz's build: only zlib among the
# external codecs (FarmShare has no jpeg, jbig, lzma, zstd or webp headers), so those
# compression schemes are compiled out in every version alike. Seeds are the tag's test/images
# TIFF files (OSS-Fuzz uses AFL's TIFF testcases, which are not in the repository), and the
# dictionary is ../libtiff/tiff.dict (OSS-Fuzz's is not in the repository either).
set -euo pipefail

VERSION=${1:?usage: build.sh <version, e.g. 4.6.0>}
HERE=$(cd "$(dirname "$0")" && pwd)
FUZZER=$(cd "$HERE/../.." && pwd)
REPO=$HERE/repo
COV=${COV:-0}
SUFFIX=; [ "$COV" = 1 ] && SUFFIX=-cov
OUT=$HERE/build/$VERSION$SUFFIX
JOBS=${SLURM_CPUS_PER_TASK:-4}

[ -d "$REPO" ] || git clone -q https://gitlab.com/libtiff/libtiff.git "$REPO"
git -C "$REPO" rev-parse -q --verify "refs/tags/v$VERSION" >/dev/null || { echo "error: no tag v$VERSION" >&2; exit 1; }

rm -rf "$OUT"
mkdir -p "$OUT/src" "$OUT/cmake" "$OUT/obj"
git -C "$REPO" archive "v$VERSION" | tar -x -C "$OUT/src"
if [ "$COV" = 1 ]; then
    FLAGS="-O1 -g -fprofile-instr-generate -fcoverage-mapping"
else
    FLAGS="-O1 -g -fsanitize-coverage=trace-pc-guard"
fi
(
    cd "$OUT/cmake"
    CC=clang CXX=clang++ CFLAGS="$FLAGS" CXXFLAGS="$FLAGS" cmake "$OUT/src" -DBUILD_SHARED_LIBS=OFF \
        -Dtiff-tools=OFF -Dtiff-tests=OFF -Dtiff-contrib=OFF -Dtiff-docs=OFF -Dcxx=ON \
        -Dzlib=ON -Dpixarlog=ON -Djpeg=OFF -Dold-jpeg=OFF -Djbig=OFF -Dlerc=OFF -Dlzma=OFF \
        -Dzstd=OFF -Dwebp=OFF -Dlibdeflate=OFF -DCMAKE_DISABLE_FIND_PACKAGE_JPEG=ON -DCMAKE_DISABLE_FIND_PACKAGE_libjpeg-turbo=ON >/dev/null
    make -s -j"$JOBS" tiff tiffxx >/dev/null
)
LIBS="$OUT/cmake/libtiff/libtiffxx.a $OUT/cmake/libtiff/libtiff.a"
INC="-I$OUT/src/libtiff -I$OUT/cmake/libtiff"
clang++ $FLAGS -std=c++11 $INC -c "$OUT/src/contrib/oss-fuzz/tiff_read_rgba_fuzzer.cc" -o "$OUT/obj/harness.o"

if [ "$COV" = 1 ]; then
    clang $FLAGS -c "$HERE/../replay_main.c" -o "$OUT/obj/replay_main.o"
    clang++ $FLAGS "$OUT/obj/harness.o" "$OUT/obj/replay_main.o" $LIBS -lz -lm -o "$OUT/replay"
    echo "built $OUT/replay"
    exit 0
fi

clang -O1 -DFREDBEAR_CXX_GUARD -c "$HERE/../harness_shim.c" -o "$OUT/obj/harness_shim.o"
clang++ -O1 -c "$HERE/../cxx_guard.cc" -o "$OUT/obj/cxx_guard.o"
(cd "$OUT/obj" && for l in $LIBS; do ar x "$l"; done)
ar rcs "$OUT/libharness.a" "$OUT"/obj/*.o
mkdir -p "$OUT/seeds"
find "$OUT/src/test/images" -maxdepth 1 -type f \( -name '*.tif' -o -name '*.tiff' \) -exec cp {} "$OUT/seeds/" \;
cp "$HERE/tiff.dict" "$OUT/"

# Relinks fuzzer/target/release/fredbear against this version; copy it out before building another.
(cd "$FUZZER" && FREDBEAR_HARNESS="$OUT/libharness.a" cargo build --release)
cp "$FUZZER/target/release/fredbear" "$OUT/fredbear"
cp "$OUT/fredbear" "$OUT/fredbear-next"
echo "built $OUT/fredbear ($(ls "$OUT/seeds" | wc -l) seeds)"
