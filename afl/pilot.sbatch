#!/usr/bin/env bash
# AFL++ pilot (docs/PLAN-AFL.md, step 2): for one target, REPS repeats in parallel, each
#   stage 1: version v from the seeds,                       SECS seconds   -> <out>/rep<r>/seeds-<v>/
#   stage 2: version v+1 from stage 1's final queue (inherited), SECS seconds -> <out>/rep<r>/inh-<v1>/
#
#   afl/slurm/fresh sbatch -J pilot-libpng afl/pilot.sbatch libpng 1.6.46 1.6.47     (from the repo root)
#
# Out of the box: one afl-fuzz instance, default settings, plus the dictionary (-x). libtiff gets
# -m 4096 (some inputs allocate GBs). Each campaign runs in node-local $TMPDIR and is copied back
# when it ends (AFL++ writes often; NFS would slow it).
#SBATCH -p interactive -q interactive -c 3 --mem=16G -t 04:40:00
#SBATCH -o afl/slurm-logs/%x-%j.out
set -uo pipefail
LIB=$1; V=$2; V1=$3
REPS=${REPS:-3}; SECS=${SECS:-7200}
ROOT=$PWD
AFL=${AFL:-$HOME/cs238/tools/AFLplusplus}
OUT=${OUT:-$ROOT/afl/runs/pilot/$LIB}
B=$ROOT/afl/targets/$LIB/build
MEM=none; [ "$LIB" = libtiff ] && MEM=4096
export AFL_NO_UI=1 AFL_SKIP_CPUFREQ=1 AFL_I_DONT_CARE_ABOUT_MISSING_CRASHES=1 AFL_NO_AFFINITY=1
echo "pilot $LIB $V -> $V1 on $(hostname), $REPS reps x 2 stages x $SECS s, AFL++ $(git -C "$AFL" describe --tags)"

campaign() {  # <rep> <version> <input dir> <dest>
    local r=$1 v=$2 in=$3 dest=$4 L
    L=$(mktemp -d "${TMPDIR:-/tmp}/afl.XXXXXX")
    AFL_TMPDIR=$L "$AFL/afl-fuzz" -i "$in" -o "$L/out" -x "$B/$v/dict" -m $MEM -s $((100 * r)) -V "$SECS" \
        -- "$B/$v/fuzz" > "$L/afl.log" 2>&1
    local st=$?
    mkdir -p "$dest"
    cp -rp "$L/out/default/." "$dest/"
    cp "$L/afl.log" "$dest/afl.log"
    rm -rf "$L"
    echo "rep $r $v: exit $st, $(grep -E '^(execs_per_sec|edges_found|corpus_count)' "$dest/fuzzer_stats" | tr -s ' ' | tr '\n' ' ')"
}

rep() {
    local r=$1 d=$OUT/rep$1
    [ -e "$d" ] && { echo "rep $r: $d exists, skipping"; return; }
    campaign "$r" "$V" "$B/$V/seeds" "$d/seeds-$V"
    # Inherited corpus: stage 1's final queue (regular files only; queue/.state is AFL's own bookkeeping).
    mkdir -p "$d/inherited-in"
    find "$d/seeds-$V/queue" -maxdepth 1 -type f -name 'id:*' -exec cp -p {} "$d/inherited-in/" \;
    campaign "$r" "$V1" "$d/inherited-in" "$d/inh-$V1"
}
export -f campaign rep
export LIB V V1 SECS OUT B AFL MEM
seq 1 "$REPS" | xargs -P "$REPS" -I{} bash -c 'rep {}'
echo "done $(date -Is)"
