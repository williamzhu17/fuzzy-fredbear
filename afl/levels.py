#!/usr/bin/env python3
"""When does each campaign level out? Reads the coverage.csv files written by afl/curves.py.

    afl/levels.py afl/runs/pilot          one table per (target, stage), rows = repeats

For each campaign: edges at the start and the end, the gain, the time to reach 90/95/99% of the
gain, and the discovery rate (edges/min) in each 10-minute window. The stopping threshold in
docs/PLAN-AFL.md is 2 edges/min (30 CPU-seconds per edge).
"""
import csv, glob, os, sys
from collections import defaultdict

WIN = 600          # rate window, seconds
FRACS = (0.90, 0.95, 0.99)


def load(path):
    with open(path) as f:
        r = list(csv.DictReader(f))
    return [float(x["t_s"]) for x in r], [int(x["edges"]) for x in r]


def at(ts, es, t):  # edges reached by time t
    v = es[0]
    for ti, ei in zip(ts, es):
        if ti > t:
            break
        v = ei
    return v


def summary(ts, es, horizon):
    e0, e1 = es[0], at(ts, es, horizon)
    gain = e1 - e0
    hit = {}
    for f in FRACS:
        target = e0 + f * gain
        hit[f] = next((t for t, e in zip(ts, es) if e >= target), horizon) / 60
    rates = [(at(ts, es, w + WIN) - at(ts, es, w)) / (WIN / 60) for w in range(0, int(horizon), WIN)]
    return e0, e1, gain, hit, rates


def main(root):
    groups = defaultdict(list)
    for p in sorted(glob.glob(os.path.join(root, "*/rep*/*/coverage.csv"))):
        parts = p.split(os.sep)
        lib, rep, camp = parts[-4], parts[-3], parts[-2]
        stage = "seeds" if camp.startswith("seeds-") else "inherited"
        stats = dict(map(str.strip, l.split(":", 1)) for l in open(os.path.join(os.path.dirname(p), "fuzzer_stats")) if ":" in l)
        horizon = float(stats["run_time"])
        groups[(lib, stage, camp.split("-", 1)[1])].append((rep, *summary(*load(p), horizon)))
    for (lib, stage, ver), rows in groups.items():
        print(f"\n## {lib} {ver}, {stage}\n")
        print("| rep | start | end | gain | t90 | t95 | t99 | rate per 10-min window (edges/min) |")
        print("|---|---|---|---|---|---|---|---|")
        for rep, e0, e1, gain, hit, rates in rows:
            print(f"| {rep} | {e0} | {e1} | {gain} | {hit[.90]:.1f} | {hit[.95]:.1f} | {hit[.99]:.1f} | "
                  + " ".join(f"{r:.1f}" for r in rates) + " |")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "afl/runs/pilot")
