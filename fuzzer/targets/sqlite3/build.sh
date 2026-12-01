#!/usr/bin/env bash
# Build one SQLite version into a fuzzer binary with SanitizerCoverage.
#
#   ./build.sh 3.54.0
#
# Produces build/<version>/: fredbear (the fuzzer), sql.dict, seeds/ (see seeds.py).
# The harness is the tag's own test/ossfuzz.c (SQLite's OSS-Fuzz "ossfuzz" target). It last
# changed at 3.51.0, so every transition from 3.51.0 on has an identical harness.
#
# Same configuration as OSS-Fuzz's projects/sqlite3/build.sh (configure, make sqlite3.c, then
# compile the amalgamation with the same -D limits), with two differences:
# - No -DSQLITE_DEBUG=1. It enables assert(), and an assertion failure aborts the in-process
#   fuzzer and ends the trial; it also slows every execution down.
# - Only the amalgamation and the harness are compiled, not the sqlite3 shell or the test tools.
# The dictionary is OSS-Fuzz's sql.dict (../../dicts/sql.dict), the same for every version.
set -euo pipefail

VERSION=${1:?usage: build.sh <version, e.g. 3.54.0>}
HERE=$(cd "$(dirname "$0")" && pwd)
FUZZER=$(cd "$HERE/../.." && pwd)
REPO=$HERE/repo
OUT=$HERE/build/$VERSION

# shellcheck source=common.sh
. "$HERE/common.sh"
amalgamation "$VERSION" "$OUT"
SRC=$OUT/src
FLAGS="-O1 -g -fsanitize-coverage=trace-pc-guard $SQLITE_DEFINES -I$SRC/bld"

mkdir -p "$OUT/obj"
clang $FLAGS -c "$SRC/bld/sqlite3.c" -o "$OUT/obj/sqlite3.o"
clang $FLAGS -c "$SRC/test/ossfuzz.c" -o "$OUT/obj/ossfuzz.o"
clang -O1 -c "$HERE/../harness_shim.c" -o "$OUT/obj/harness_shim.o"
ar rcs "$OUT/libharness.a" "$OUT"/obj/*.o

cp "$FUZZER/dicts/sql.dict" "$OUT/"
python3 -I "$HERE/seeds.py" "$REPO" "$OUT/seeds"

# Relinks fuzzer/target/release/fredbear against this version; copy it out before building another.
(cd "$FUZZER" && FREDBEAR_HARNESS="$OUT/libharness.a" cargo build --release)
cp "$FUZZER/target/release/fredbear" "$OUT/fredbear"
echo "built $OUT/fredbear ($(ls "$OUT/seeds" | wc -l) seeds)"
