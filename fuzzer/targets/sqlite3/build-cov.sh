#!/usr/bin/env bash
# Build one SQLite version for independent coverage measurement (as FuzzBench does): the
# amalgamation and the same test/ossfuzz.c harness, compiled with Clang source-based coverage
# and linked with ../replay_main.c instead of the fuzzer. Same configuration as build.sh.
#
#   ./build-cov.sh 3.54.0      -> build/3.54.0-cov/replay
#
# Score a set of inputs with scripts/coverage.py.
set -euo pipefail

VERSION=${1:?usage: build-cov.sh <version, e.g. 3.54.0>}
HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$HERE/repo
OUT=$HERE/build/$VERSION-cov

# shellcheck source=common.sh
. "$HERE/common.sh"
amalgamation "$VERSION" "$OUT"
SRC=$OUT/src
FLAGS="-O1 -g -fprofile-instr-generate -fcoverage-mapping $SQLITE_DEFINES -I$SRC/bld"
clang $FLAGS "$SRC/bld/sqlite3.c" "$SRC/test/ossfuzz.c" "$HERE/../replay_main.c" \
    -lm -lpthread -ldl -o "$OUT/replay"
echo "built $OUT/replay"
