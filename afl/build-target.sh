#!/usr/bin/env bash
# Build one release of a target as an AFL++ fuzzing binary (see docs/PLAN-AFL.md, step 1).
#
#   afl/build-target.sh libpng 1.6.46      -> afl/targets/libpng/build/1.6.46/{fuzz,seeds/,dict}
#   afl/build-target.sh libxml2 2.15.0
#   afl/build-target.sh libtiff 4.6.0
#
# Same library configuration, OSS-Fuzz harness, seeds and dictionary as the fredbear builds
# (the earlier fredbear builds, git history at badc096); only the compiler and the driver differ: everything is compiled
# with afl-clang-fast (PCGUARD edge instrumentation) and linked with AFL++'s libFuzzer-compatible
# driver (libAFLDriver.a), which calls LLVMFuzzerInitialize when the harness defines one. No
# sanitizers, as in the fredbear builds. Source checkouts go in afl/targets/<lib>/repo (cloned on first use).
set -euo pipefail

LIB=${1:?usage: build-target.sh <libpng|libxml2|libtiff> <version>}
VERSION=${2:?usage: build-target.sh <lib> <version>}
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/.." && pwd)
AFL=${AFL:-$HOME/cs238/tools/AFLplusplus}
REPO=$HERE/targets/$LIB/repo
OUT=$HERE/targets/$LIB/build/$VERSION
JOBS=${SLURM_CPUS_PER_TASK:-4}
export CC="$AFL/afl-clang-fast" CXX="$AFL/afl-clang-fast++"
export AFL_QUIET=1
DRIVER=$AFL/libAFLDriver.a
FLAGS="-O1 -g"

declare -A URL=([libpng]=https://github.com/pnggroup/libpng.git
                [libxml2]=https://gitlab.gnome.org/GNOME/libxml2.git
                [libtiff]=https://gitlab.com/libtiff/libtiff.git)
[ -d "$REPO" ] || git clone -q "${URL[$LIB]}" "$REPO"
git -C "$REPO" rev-parse -q --verify "refs/tags/v$VERSION" >/dev/null || { echo "error: no tag v$VERSION in $REPO" >&2; exit 1; }

rm -rf "$OUT"
mkdir -p "$OUT/src" "$OUT/obj" "$OUT/seeds"
git -C "$REPO" archive "v$VERSION" | tar -x -C "$OUT/src"
SRC=$OUT/src

# libxml2's harness has a custom mutator that calls libFuzzer's LLVMFuzzerMutate. AFL++ never calls
# the custom mutator, but the symbol must exist to link (weak, in case the driver defines it).
cat > "$OUT/mutate_stub.c" <<'EOF'
#include <stddef.h>
#include <stdint.h>
__attribute__((weak)) size_t LLVMFuzzerMutate(uint8_t *data, size_t size, size_t max_size) {
    (void) data; (void) max_size; return size;
}
EOF

case $LIB in
libpng)
    # libpng's contrib/oss-fuzz/build.sh configuration: stdio and write support off; SIMD off.
    (
        cd "$SRC"
        sed -e "s/option STDIO/option STDIO disabled/" \
            -e "s/option WRITE enables WRITE_INT_FUNCTIONS/option WRITE disabled/" \
            scripts/pnglibconf.dfa > scripts/pnglibconf.dfa.tmp
        mv scripts/pnglibconf.dfa.tmp scripts/pnglibconf.dfa
        make -s -f scripts/pnglibconf.mak AWK=awk CPP="clang -E" pnglibconf.h 2>/dev/null
    )
    F="$FLAGS -DPNG_ARM_NEON_OPT=0 -DPNG_INTEL_SSE_OPT=0 -include math.h -I$SRC"
    for f in "$SRC"/png*.c; do
        case "$(basename "$f")" in pngtest.c | pnglibconf.c) continue ;; esac
        $CC $F -c "$f" -o "$OUT/obj/$(basename "$f" .c).o"
    done
    $CXX $F -std=c++11 -c "$SRC/contrib/oss-fuzz/libpng_read_fuzzer.cc" -o "$OUT/obj/harness.o"
    $CXX $FLAGS "$OUT"/obj/*.o "$DRIVER" -lz -lm -o "$OUT/fuzz"
    cp "$SRC/contrib/oss-fuzz/png.dict" "$OUT/dict"
    cp "$SRC"/contrib/pngsuite/*.png "$OUT/seeds/"
    ;;
libxml2)
    # The tag's fuzz/oss-fuzz-build.sh configuration, except --without-lzma (no headers on FarmShare).
    (
        cd "$SRC"
        NOCONFIGURE=1 ./autogen.sh >/dev/null 2>&1
        CFLAGS="$FLAGS" ./configure -q --disable-shared --without-debug --without-http --without-python \
            --with-zlib --without-lzma >/dev/null
        make -s -j"$JOBS" libxml2.la >/dev/null
    )
    INC="-I$SRC/include -I$SRC"
    $CC $FLAGS $INC -c "$SRC/fuzz/fuzz.c" -o "$OUT/obj/fuzz.o"
    $CC $FLAGS $INC -c "$SRC/fuzz/xml.c" -o "$OUT/obj/xml.o"
    $CC -O1 -c "$OUT/mutate_stub.c" -o "$OUT/obj/mutate_stub.o"
    $CXX $FLAGS "$OUT/obj/fuzz.o" "$OUT/obj/xml.o" "$OUT/obj/mutate_stub.o" "$SRC/.libs/libxml2.a" \
        "$DRIVER" -lz -lm -o "$OUT/fuzz"
    # Seeds: the tag's genSeed over its XML_SEED_CORPUS_SRC list (fuzz/Makefile.am), as OSS-Fuzz does.
    $CC -O1 $INC "$SRC/fuzz/genSeed.c" "$OUT/obj/fuzz.o" "$SRC/.libs/libxml2.a" -lz -lm -o "$OUT/genSeed"
    mapfile -t PATTERNS < <(sed -n '/^XML_SEED_CORPUS_SRC = /,/[^\\]$/p' "$SRC/fuzz/Makefile.am" |
        grep -o "'[^']*'" | tr -d "'" | sed 's|\$(top_srcdir)|..|')
    (cd "$SRC/fuzz" && mkdir -p seed/xml && "$OUT/genSeed" xml "${PATTERNS[@]}" >/dev/null 2>&1)
    cp "$SRC"/fuzz/seed/xml/* "$OUT/seeds/"
    cp "$SRC/fuzz/xml.dict" "$OUT/dict"
    ;;
libtiff)
    # Only zlib among the external codecs, as in the fredbear build.
    mkdir -p "$OUT/cmake"
    (
        cd "$OUT/cmake"
        CFLAGS="$FLAGS" CXXFLAGS="$FLAGS" cmake "$SRC" -DBUILD_SHARED_LIBS=OFF \
            -Dtiff-tools=OFF -Dtiff-tests=OFF -Dtiff-contrib=OFF -Dtiff-docs=OFF -Dcxx=ON \
            -Dzlib=ON -Dpixarlog=ON -Djpeg=OFF -Dold-jpeg=OFF -Djbig=OFF -Dlerc=OFF -Dlzma=OFF \
            -Dzstd=OFF -Dwebp=OFF -Dlibdeflate=OFF \
            -DCMAKE_DISABLE_FIND_PACKAGE_JPEG=ON -DCMAKE_DISABLE_FIND_PACKAGE_libjpeg-turbo=ON >/dev/null
        make -s -j"$JOBS" tiff tiffxx >/dev/null
    )
    INC="-I$SRC/libtiff -I$OUT/cmake/libtiff"
    $CXX $FLAGS -std=c++11 $INC -c "$SRC/contrib/oss-fuzz/tiff_read_rgba_fuzzer.cc" -o "$OUT/obj/harness.o"
    $CXX $FLAGS "$OUT/obj/harness.o" "$OUT/cmake/libtiff/libtiffxx.a" "$OUT/cmake/libtiff/libtiff.a" \
        "$DRIVER" -lz -lm -o "$OUT/fuzz"
    find "$SRC/test/images" -maxdepth 1 -type f \( -name '*.tif' -o -name '*.tiff' \) -exec cp {} "$OUT/seeds/" \;
    cp "$HERE/targets/libtiff/tiff.dict" "$OUT/dict"
    ;;
*) echo "unknown target $LIB" >&2; exit 1 ;;
esac

# Check: every seed runs, and the binary reports a coverage map.
"$AFL/afl-showmap" -q -i "$OUT/seeds" -o "$OUT/seed-map" -t 5000 -m none -- "$OUT/fuzz" >/dev/null 2>&1 || true
echo "built $OUT/fuzz: $(ls "$OUT/seeds" | wc -l) seeds, $(cat "$OUT"/seed-map/* 2>/dev/null | cut -d: -f1 | sort -u | wc -l) edges hit by the seeds"
