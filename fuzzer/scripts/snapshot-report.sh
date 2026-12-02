#!/usr/bin/env bash
# Save one round of report runs (docs/REPORT-PLAN.md) in two parts:
#   results/<name>/        small files, meant for git (~3 MB): per transition analysis.txt,
#                          choose-n.txt, coverage-llvm.csv, tasks.txt; per run coverage.csv and
#                          time.txt; the driver's jobs file and log.
#   <archive dir>/<name>.tar.zst  everything under runs/ for the three targets, plus slurm-logs/
#                          (queues, batches.jsonl, crashes, inherited corpora); not for git.
#
#   scripts/snapshot-report.sh report-v1 ~/cs238/fredbear-data
# Run from fuzzer/. Restore the archive with: tar -I zstd -xf <name>.tar.zst  (from fuzzer/).
set -euo pipefail
NAME=${1:?usage: snapshot-report.sh <name> <archive dir>}
ARCHIVE_DIR=${2:?}
OUT=results/$NAME
[ -e "$OUT" ] && { echo "error: $OUT exists" >&2; exit 1; }
mkdir -p "$OUT" "$ARCHIVE_DIR"
[ -e "$ARCHIVE_DIR/$NAME.tar.zst" ] && { echo "error: $ARCHIVE_DIR/$NAME.tar.zst exists" >&2; exit 1; }

for t in libpng libxml2 sqlite3; do
    for d in runs/$t/base-*-[0-9] runs/$t/small/*-[0-9]* runs/$t/large/*-[0-9]*; do
        [ -d "$d" ] || continue
        dst=$OUT/${d#runs/}; mkdir -p "$dst"
        for f in coverage.csv time.txt start_epoch; do [ -f "$d/$f" ] && cp "$d/$f" "$dst/"; done
    done
    for l in small large; do
        for f in analysis.txt choose-n.txt coverage-llvm.csv tasks.txt; do
            [ -f "runs/$t/$l/$f" ] && cp "runs/$t/$l/$f" "$OUT/$t/$l/"
        done
    done
done
cp runs/report-jobs.tsv "$OUT/"
cp runs/report-monitor.log "$OUT/report-monitor.txt"   # *.log is gitignored
{
    echo "# $NAME"
    echo
    echo "Snapshot of the report runs taken $(date -Is) at commit $(git rev-parse --short HEAD)$(git diff --quiet HEAD -- . || echo ' (with uncommitted changes)')."
    echo "The full runs (queues, batches.jsonl, inherited corpora, Slurm logs) are in"
    echo "\`$NAME.tar.zst\` ($(basename "$ARCHIVE_DIR")/), sha256 in \`ARCHIVE.sha256\`."
    echo "Restore from fuzzer/ with \`tar -I zstd -xf $NAME.tar.zst\`."
} > "$OUT/README.md"

tar -I 'zstd -3 -T0' -cf "$ARCHIVE_DIR/$NAME.tar.zst" \
    runs/libpng runs/libxml2 runs/sqlite3 runs/report-jobs.tsv runs/report-monitor.log slurm-logs
(cd "$ARCHIVE_DIR" && sha256sum "$NAME.tar.zst") | tee "$OUT/ARCHIVE.sha256"
du -sh "$OUT" "$ARCHIVE_DIR/$NAME.tar.zst"
