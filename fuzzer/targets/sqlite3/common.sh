# Shared by build.sh and build-cov.sh (sourced, not run). Expects HERE and REPO to be set.

# OSS-Fuzz's limits from projects/sqlite3/build.sh, minus -DSQLITE_DEBUG=1 (see build.sh).
SQLITE_DEFINES="-DSQLITE_MAX_LENGTH=128000000 -DSQLITE_MAX_SQL_LENGTH=128000000 \
-DSQLITE_MAX_MEMORY=25000000 -DSQLITE_PRINTF_PRECISION_LIMIT=1048576 -DSQLITE_MAX_PAGE_COUNT=16384"

# amalgamation <version> <out dir>: export the tag into <out>/src and generate
# <out>/src/bld/sqlite3.c and sqlite3.h with the tag's own configure (needs tclsh).
amalgamation() {
    local version=$1 out=$2 tag=version-$1 jobs=${SLURM_CPUS_PER_TASK:-4}
    [ -d "$REPO" ] || git clone -q --filter=blob:none https://github.com/sqlite/sqlite.git "$REPO"
    if ! git -C "$REPO" rev-parse -q --verify "refs/tags/$tag" >/dev/null; then
        echo "error: no tag $tag in $REPO" >&2
        exit 1
    fi
    command -v tclsh >/dev/null || { echo "error: tclsh is needed to generate sqlite3.c" >&2; exit 1; }
    rm -rf "$out"
    mkdir -p "$out/src/bld"
    git -C "$REPO" archive "$tag" | tar -x -C "$out/src"
    (
        cd "$out/src/bld"
        ../configure >/dev/null
        make -s -j"$jobs" sqlite3.c >/dev/null
    )
    # The amalgamation must carry the tag's version, or the wrong source was exported.
    grep -q "#define SQLITE_VERSION *\"$version\"" "$out/src/bld/sqlite3.h" ||
        { echo "error: sqlite3.h is not version $version" >&2; exit 1; }
}
