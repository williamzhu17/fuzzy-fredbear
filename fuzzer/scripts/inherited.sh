#!/usr/bin/env bash
# List the inherited corpus of a transition: the union of the three base runs' queues.
#   scripts/inherited.sh 2.14.5   -> runs/xml/inherited-2.14.5.names (sorted unique file names,
#                                    read by run-trial.sh) and .paths (one path per name, read by
#                                    coverage.py)
#   DIR=runs scripts/inherited.sh 1.6.46   -> the same for libpng (runs/base-1.6.46-{1,2,3})
# Queue file names are content hashes, so equal names are equal inputs.
set -euo pipefail
OLD=${1:?usage: inherited.sh <old version>}
D=${DIR:-runs/xml}
R=$D/base-$OLD
for i in 1 2 3; do
    ls "$R-$i/queue" | grep -v '^\.' | sed "s|^|$R-$i/queue/|"
done | awk -F/ '!seen[$NF]++' > "$D/inherited-$OLD.paths"
sed 's|.*/||' "$D/inherited-$OLD.paths" | sort > "$D/inherited-$OLD.names"
wc -l "$D/inherited-$OLD.names"
