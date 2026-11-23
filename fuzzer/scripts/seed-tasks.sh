#!/usr/bin/env bash
# Print one trial command per line for seed-scheduling experiments on libxml2.
#   scripts/seed-tasks.sh <out root> <secs> "<seeds>" <corpus version> <binary version> <arm>=<flags> ...
# Every trial starts from the merged base-run queues of <corpus version> (runs/xml/base-<v>-{1,2,3})
# and runs targets/libxml2/build/<binary version>/fredbear with uniform operator choice; an arm's
# flags pick the seed policy, e.g.  ts-transfer="--seeds ts-transfer --seed-prior runs/.../prior.csv".
# BIN=<name> runs build/<binary version>/<name> instead of fredbear. EXTRA_CORPUS="<dirs>" adds
# corpus directories, and NAMES=<file> replaces the inherited names list to match.
# Out folders are <root>/<arm>-<seed>. Seeds are the outer loop so each wave mixes all arms.
ROOT=$1; SECS=$2; SEEDS=$3; CV=$4; BV=$5; shift 5
R=runs/xml/base-$CV; B=targets/libxml2/build/$BV; BIN=${BIN:-fredbear}
NAMES=${NAMES:-runs/xml/inherited-$CV.names}
for s in $SEEDS; do for arm in "$@"; do
  name=${arm%%=*}; flags=${arm#*=}
  echo "scripts/run-trial.sh $ROOT/$name-$s $NAMES $B/$BIN --target harness --policy uniform --corpus $R-1/queue $R-2/queue $R-3/queue${EXTRA_CORPUS:+ $EXTRA_CORPUS} --dict $B/xml.dict --secs $SECS --seed $s $flags"
done; done
