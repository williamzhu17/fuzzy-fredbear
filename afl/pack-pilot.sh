#!/usr/bin/env bash
# Pack the Nov 30 pilot (afl/runs/pilot) into data/afl-pilot/ with afl/pack.py. Run from the repo root, on a
# compute node: afl/slurm/fresh srun -n 1 -p interactive -q interactive -c 8 --mem=16G afl/pack-pilot.sh
# inherited-in/ is not kept: it is the id:* files of the same rep's seeds-<v>/queue.
set -euo pipefail
declare -A PAIR=([libpng]="1.6.46 1.6.47" [libxml2]="2.15.0 2.15.1" [libtiff]="4.6.0 4.7.0")
for lib in libpng libxml2 libtiff; do
  read v v1 <<< "${PAIR[$lib]}"
  for r in 1 2 3; do
    for c in seeds-$v inh-$v1; do
      src=afl/runs/pilot/$lib/rep$r/$c
      [ -d $src ] || continue
      if [ $c = seeds-$v ]; then stage=seeds; ver=$v; start="seeds of $v"; else stage=inherited; ver=$v1; start="final queue of rep$r/seeds-$v"; fi
      echo "$src data/afl-pilot/$lib/rep$r/$c lib=$lib rep=$r stage=$stage version=$ver start_corpus='$start' seed=$((100*r)) secs=7200 aflpp=v5.03c slurm_job=$(case $lib in libpng) echo 2044758;; libxml2) echo 2044759;; libtiff) echo 2044760;; esac)"
    done
  done
done | xargs -P 8 -L 1 .venv/bin/python afl/pack.py
