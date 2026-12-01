#!/usr/bin/env bash
# List the inherited corpus of a transition: the union of the three base runs' queues.
#   scripts/inherited.sh <target> <old version>   e.g. scripts/inherited.sh sqlite3 3.53.0
#     reads runs/<target>/base-<old>-{1,2,3}, writes runs/<target>/inherited-<old>.names and .paths
#   scripts/inherited.sh <old version>            the pilots' libxml2 layout: runs/xml/
# .names holds the sorted unique file names (read by run-trial.sh) and .paths one path per name
# (read by coverage.py). Queue file names are content hashes, so equal names are equal inputs.
# RUNS (default runs) is the root, as in scripts/tasks.sh.
set -euo pipefail
if [ $# -eq 2 ]; then
    DIR=${RUNS:-runs}/$1; OLD=$2
else
    DIR=runs/xml; OLD=${1:?usage: inherited.sh <target> <old version>}
fi
R=$DIR/base-$OLD
for i in 1 2 3; do
    ls "$R-$i/queue" | grep -v '^\.' | sed "s|^|$R-$i/queue/|"
done | awk -F/ '!seen[$NF]++' > "$DIR/inherited-$OLD.paths"
sed 's|.*/||' "$DIR/inherited-$OLD.paths" | sort > "$DIR/inherited-$OLD.names"
wc -l "$DIR/inherited-$OLD.names"
